# SPDX-License-Identifier: GPL-2.0-only
"""Cliente ACP contra un OpenCode simulado (protocolo session/request_permission real)."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

import acp_api
from acp_api import ACPError, OpenCodeRPCController, ejecutar_tarea_opencode
from tests.fakes import TOOL_CALL, FakeOpenCode

pytestmark = pytest.mark.unit


@pytest.fixture
def hermes() -> Iterator[AsyncMock]:
    with patch("acp_api.consultar_hermes", new_callable=AsyncMock) as mock:
        mock.return_value = ("approved", "")
        yield mock


def _spawn(agent: FakeOpenCode) -> Any:
    return patch("acp_api.asyncio.create_subprocess_exec", new=AsyncMock(return_value=agent.process))


class TestFlujoBasico:
    @pytest.mark.asyncio
    async def test_handshake_prompt_y_cierre(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("OPENCODE_CONTAINER", "worker")
        monkeypatch.setenv("OPENCODE_WORKSPACE", "/srv/ws")
        agent = FakeOpenCode(stderr_lines=(b"log de opencode\n",))
        with _spawn(agent) as spawn:
            resultado = await OpenCodeRPCController("saluda").run()

        assert resultado == "Hola mundo"
        assert spawn.call_args.args[:6] == ("docker", "exec", "-i", "worker", "opencode", "acp")
        assert spawn.call_args.kwargs["limit"] == acp_api.STREAM_LIMIT
        init = agent.requests("initialize")[0]["params"]
        assert init["protocolVersion"] == 1
        assert init["clientCapabilities"] == {"fs": {"readTextFile": False, "writeTextFile": False}, "terminal": False}
        assert "notifications/initialized" not in {m.get("method") for m in agent.received}
        assert agent.requests("session/new")[0]["params"] == {"cwd": "/srv/ws", "mcpServers": []}
        assert agent.prompts == ["saluda"]
        assert agent.process.stdin.closed is True
        assert agent.process.returncode == 0

    @pytest.mark.asyncio
    @pytest.mark.parametrize("stop_reason", ["end_turn", "max_tokens", "refusal", "cancelled"])
    async def test_cualquier_stop_reason_termina(self, stop_reason: str) -> None:
        """Regresión A2: solo `end_turn` cerraba el flujo; el resto colgaba la tarea."""
        agent = FakeOpenCode(stop_reason=stop_reason)
        with _spawn(agent):
            assert await OpenCodeRPCController("x").run() == "Hola mundo"

    @pytest.mark.asyncio
    async def test_lineas_basura_se_ignoran(self) -> None:
        agent = FakeOpenCode(
            extra_lines=(
                b"\n",
                b"no es json\n",
                b"[1, 2]\n",
                b'{"jsonrpc": "2.0", "id": 999, "result": {}}\n',
                b'{"jsonrpc": "2.0", "id": "x", "result": {}}\n',
                b'{"jsonrpc": "2.0", "method": "session/update", "params": {"update": "raro"}}\n',
                b'{"jsonrpc": "2.0", "method": "otra/notificacion", "params": []}\n',
                b'{"jsonrpc": "2.0", "method": "session/update", "params": {"update": '
                b'{"sessionUpdate": "agent_message_chunk", "content": {"type": "image"}}}}\n',
            )
        )
        with _spawn(agent):
            assert await OpenCodeRPCController("x").run() == "Hola mundo"


class TestPermisos:
    @pytest.mark.asyncio
    async def test_aprobado_responde_allow_once(self, hermes: AsyncMock) -> None:
        agent = FakeOpenCode(permissions_per_prompt=1)
        with _spawn(agent):
            await OpenCodeRPCController("x").run()

        hermes.assert_awaited_once_with(TOOL_CALL)
        assert agent.permission_responses[0]["result"] == {"outcome": {"outcome": "selected", "optionId": "allow-once"}}
        assert agent.prompts == ["x"]

    @pytest.mark.asyncio
    async def test_rechazo_con_sugerencia_reprompt_tras_el_turno(self, hermes: AsyncMock) -> None:
        hermes.return_value = ("rejected", "usa una ruta dentro de /workspace")
        agent = FakeOpenCode(permissions_per_prompt=1)
        with _spawn(agent):
            await OpenCodeRPCController("x").run()

        assert agent.permission_responses[0]["result"] == {
            "outcome": {"outcome": "selected", "optionId": "reject-once"}
        }
        assert len(agent.prompts) == 2
        assert "usa una ruta dentro de /workspace" in agent.prompts[1]
        # El re-prompt solo se envía cuando el turno anterior ha terminado.
        prompt_ids = [m["id"] for m in agent.requests("session/prompt")]
        assert len(set(prompt_ids)) == 2

    @pytest.mark.asyncio
    async def test_rechazo_sin_sugerencia_no_reprompt(self, hermes: AsyncMock) -> None:
        hermes.return_value = ("rejected", "")
        agent = FakeOpenCode(permissions_per_prompt=1)
        with _spawn(agent):
            await OpenCodeRPCController("x").run()
        assert agent.prompts == ["x"]

    @pytest.mark.asyncio
    async def test_limite_de_rondas_de_feedback(self, hermes: AsyncMock, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("MAX_FEEDBACK_ROUNDS", "2")
        hermes.return_value = ("rejected", "no")
        agent = FakeOpenCode(permissions_per_prompt=1, permissions_every_prompt=True)
        with _spawn(agent):
            await OpenCodeRPCController("x").run()
        assert len(agent.prompts) == 3

    @pytest.mark.asyncio
    async def test_sin_opciones_compatibles_cancela(self, hermes: AsyncMock) -> None:
        agent = FakeOpenCode(permissions_per_prompt=1, options=[{"optionId": "a", "kind": "allow_always"}])
        with _spawn(agent):
            await OpenCodeRPCController("x").run()
        assert agent.permission_responses[0]["result"] == {"outcome": {"outcome": "cancelled"}}

    @pytest.mark.asyncio
    async def test_peticion_sin_toolcall_audita_params(self, hermes: AsyncMock) -> None:
        controller = OpenCodeRPCController("x")
        result = await controller._resolve_permission({"options": []})
        hermes.assert_awaited_once_with({"request": {"options": []}})
        assert result == {"outcome": {"outcome": "cancelled"}}

    @pytest.mark.asyncio
    async def test_metodo_no_soportado_devuelve_error_jsonrpc(self) -> None:
        agent = FakeOpenCode(agent_requests=(("fs/read_text_file", {"path": "/etc/passwd"}),))
        with _spawn(agent):
            await OpenCodeRPCController("x").run()
        error = agent.agent_request_responses[0]["error"]
        assert error["code"] == acp_api.JSONRPC_METHOD_NOT_FOUND


class TestErrores:
    @pytest.mark.asyncio
    async def test_sin_pipes(self) -> None:
        process = MagicMock(stdin=None, stdout=None, returncode=None)
        process.wait = AsyncMock(return_value=0)
        spawn = patch("acp_api.asyncio.create_subprocess_exec", new=AsyncMock(return_value=process))
        with spawn, pytest.raises(RuntimeError, match="streams"):
            await OpenCodeRPCController("x").run()

    @pytest.mark.asyncio
    async def test_error_jsonrpc_de_opencode(self) -> None:
        agent = FakeOpenCode(errors={"session/new": {"code": -32000, "message": "boom"}})
        with _spawn(agent), pytest.raises(ACPError, match="boom"):
            await OpenCodeRPCController("x").run()
        assert agent.process.returncode is not None

    @pytest.mark.asyncio
    async def test_session_id_invalido(self) -> None:
        agent = FakeOpenCode(results={"session/new": {"sessionId": ""}})
        with _spawn(agent), pytest.raises(ACPError, match="sessionId"):
            await OpenCodeRPCController("x").run()

    @pytest.mark.asyncio
    async def test_canal_cerrado_falla_peticiones_pendientes(self) -> None:
        agent = FakeOpenCode(hang_prompt=True)
        with _spawn(agent):
            controller = OpenCodeRPCController("x")
            tarea = asyncio.create_task(controller.run())
            await asyncio.wait_for(agent.prompt_received.wait(), timeout=2)
            agent.process.exit(1)
            with pytest.raises(ACPError, match="cerró"):
                await tarea
        with pytest.raises(ACPError, match="cerrado"):
            await controller.request("session/prompt", {})

    @pytest.mark.asyncio
    async def test_linea_demasiado_larga_cierra_canal(self) -> None:
        """Regresión A4: líneas > límite del StreamReader abortaban sin control."""
        agent = FakeOpenCode(stdout_limit=256, chunks=("x" * 1000,))
        with _spawn(agent), pytest.raises(ACPError, match="cerró"):
            await OpenCodeRPCController("x").run()

    @pytest.mark.asyncio
    async def test_write_sin_proceso(self) -> None:
        with pytest.raises(ACPError, match="no está iniciado"):
            await OpenCodeRPCController("x")._write({})

    @pytest.mark.asyncio
    async def test_timeout_global_escala_a_kill(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Regresión A2/A3: sin timeout global ni limpieza garantizada del proceso."""
        monkeypatch.setenv("OPENCODE_TASK_TIMEOUT", "0.05")
        monkeypatch.setattr(OpenCodeRPCController, "CLOSE_TIMEOUT", 0.01)
        agent = FakeOpenCode(hang_prompt=True, ignore_stdin_close=True)
        agent.process.ignore_terminate = True
        with _spawn(agent), pytest.raises(ACPError, match="límite"):
            await OpenCodeRPCController("x").run()
        assert agent.process.terminated is True
        assert agent.process.killed is True

    @pytest.mark.asyncio
    async def test_close_idempotente_sin_proceso(self) -> None:
        controller = OpenCodeRPCController("x")
        await controller.close()
        await controller.close()


class TestEjecutarTarea:
    @pytest.mark.asyncio
    async def test_respeta_limite_de_concurrencia(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("MAX_CONCURRENT_TASKS", "1")
        activos = 0
        maximo = 0

        async def fake_run(self: OpenCodeRPCController) -> str:
            nonlocal activos, maximo
            activos += 1
            maximo = max(maximo, activos)
            await asyncio.sleep(0.01)
            activos -= 1
            return self.instruccion

        monkeypatch.setattr(OpenCodeRPCController, "run", fake_run)
        resultados = await asyncio.gather(*(ejecutar_tarea_opencode(f"t{i}") for i in range(3)))
        assert resultados == ["t0", "t1", "t2"]
        assert maximo == 1

    @pytest.mark.asyncio
    async def test_aislamiento_por_workdir_y_paralelismo_entre_directorios(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Decision #5: mismo workdir se serializa; distintos workdir corren en paralelo."""
        monkeypatch.setenv("MAX_CONCURRENT_TASKS", "2")
        activos_por_dir: dict[str, int] = {}
        max_mismo_dir = 0
        activos_totales = 0
        max_totales = 0

        async def fake_run(self: OpenCodeRPCController) -> str:
            nonlocal max_mismo_dir, activos_totales, max_totales
            activos_totales += 1
            max_totales = max(max_totales, activos_totales)
            activos_por_dir[self.workspace] = activos_por_dir.get(self.workspace, 0) + 1
            max_mismo_dir = max(max_mismo_dir, activos_por_dir[self.workspace])
            await asyncio.sleep(0.02)
            activos_por_dir[self.workspace] -= 1
            activos_totales -= 1
            return self.workspace

        monkeypatch.setattr(OpenCodeRPCController, "run", fake_run)
        res = await asyncio.gather(
            ejecutar_tarea_opencode("a1", workdir="proj-a"),
            ejecutar_tarea_opencode("a2", workdir="proj-a"),
            ejecutar_tarea_opencode("b1", workdir="proj-b"),
        )
        assert list(res) == ["/workspace/proj-a", "/workspace/proj-a", "/workspace/proj-b"]
        assert max_mismo_dir == 1
        assert max_totales == 2

    @pytest.mark.asyncio
    async def test_mismo_workspace_por_defecto_y_punto_se_serializan(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Regresión §1.4 / Decision #5: workdir=None y workdir='.' apuntan a /workspace y no pueden solaparse."""
        monkeypatch.setenv("MAX_CONCURRENT_TASKS", "3")
        en_vuelo = 0
        max_solapados = 0

        async def fake_run(self: OpenCodeRPCController) -> str:
            nonlocal en_vuelo, max_solapados
            en_vuelo += 1
            max_solapados = max(max_solapados, en_vuelo)
            await asyncio.sleep(0.02)
            en_vuelo -= 1
            return self.workspace

        monkeypatch.setattr(OpenCodeRPCController, "run", fake_run)
        salidas = await asyncio.gather(
            ejecutar_tarea_opencode("t-none-1"),
            ejecutar_tarea_opencode("t-none-2"),
            ejecutar_tarea_opencode("t-dot", workdir="."),
        )
        assert list(salidas) == ["/workspace", "/workspace", "/workspace"]
        assert max_solapados == 1


class TestMultiTurnoYNoBloqueo:
    @pytest.mark.asyncio
    async def test_une_rondas_con_doble_salto_y_acota_max_output_chars(
        self, hermes: AsyncMock, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Decision #4: rondas multi-turno separadas por \\n\\n y acotadas por MAX_OUTPUT_CHARS."""
        hermes.return_value = ("rejected", "corrige")
        monkeypatch.setenv("MAX_FEEDBACK_ROUNDS", "1")
        agent = FakeOpenCode(chunks=("Ronda", " texto"), permissions_per_prompt=1)
        with _spawn(agent):
            salida = await OpenCodeRPCController("x").run()
        assert salida == "Ronda texto\n\nRonda texto"

        monkeypatch.setenv("MAX_OUTPUT_CHARS", "8")
        ctrl = OpenCodeRPCController("x")
        ctrl._append_output_chunk("")
        ctrl._append_output_chunk("12345")
        ctrl._append_output_chunk("67890")
        ctrl._append_output_chunk("extra")
        assert ctrl.respuesta_final == "12345678"

    @pytest.mark.asyncio
    async def test_read_loop_no_se_bloquea_mientras_hermes_audita(self) -> None:
        """Regresión §1.1: _read_loop sigue drenando stdout durante consultar_hermes."""
        entered_audit = asyncio.Event()
        release_audit = asyncio.Event()

        async def slow_hermes(_accion: dict[str, Any]) -> tuple[str, str]:
            entered_audit.set()
            await release_audit.wait()
            return "approved", ""

        agent = FakeOpenCode(chunks=(), permissions_per_prompt=1, hang_prompt=True)
        with patch("acp_api.consultar_hermes", side_effect=slow_hermes), _spawn(agent):
            controller = OpenCodeRPCController("x")
            run_task = asyncio.create_task(controller.run())
            await asyncio.wait_for(entered_audit.wait(), timeout=2.0)
            agent.emit(
                {
                    "jsonrpc": "2.0",
                    "method": "session/update",
                    "params": {
                        "sessionId": "s-1",
                        "update": {
                            "sessionUpdate": "agent_message_chunk",
                            "content": {"type": "text", "text": "drenado-en-vuelo"},
                        },
                    },
                }
            )
            await asyncio.sleep(0.02)
            assert controller.respuesta_final == "drenado-en-vuelo"
            release_audit.set()
            await asyncio.sleep(0.02)
            prompt_id = agent.requests("session/prompt")[0]["id"]
            agent.emit({"jsonrpc": "2.0", "id": prompt_id, "result": {"stopReason": "end_turn"}})
            assert await asyncio.wait_for(run_task, timeout=2.0) == "drenado-en-vuelo"

    @pytest.mark.asyncio
    async def test_write_broken_pipe_se_traduce_a_acperror_sin_fugas(self) -> None:
        """BrokenPipeError en stdin.drain debe convertirse en ACPError y limpiar _pending / _agent_tasks."""
        ctrl = OpenCodeRPCController("x")
        stdin = MagicMock()
        stdin.drain = AsyncMock(side_effect=BrokenPipeError("tubería rota"))
        proc = MagicMock()
        proc.stdin = stdin
        ctrl.process = proc

        with pytest.raises(ACPError, match="canal ACP"):
            await ctrl.request("initialize", {})
        assert ctrl._pending == {}

        # En tarea supervisada de permiso, el ACPError se suprime sin dejar excepciones huérfanas.
        await ctrl.handle_message({"jsonrpc": "2.0", "id": 77, "method": "fs/read_text_file", "params": {}})
        await asyncio.gather(*tuple(ctrl._agent_tasks))
        assert ctrl._agent_tasks == set()


class TestResolveWorkdir:
    def test_rutas_validas(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("OPENCODE_WORKSPACE", "/workspace")
        assert acp_api.resolve_workdir(None) == "/workspace"
        assert acp_api.resolve_workdir("api/v1") == "/workspace/api/v1"
        assert acp_api.resolve_workdir("/workspace/sub") == "/workspace/sub"

    @pytest.mark.parametrize(
        "workdir_invalido",
        ["", "   ", "../etc", "../../root", "/etc/passwd", "/workspace-evil", "sub\x00dir", "sub\ndir"],
    )
    def test_rechaza_escape_o_control(self, monkeypatch: pytest.MonkeyPatch, workdir_invalido: str) -> None:
        monkeypatch.setenv("OPENCODE_WORKSPACE", "/workspace")
        with pytest.raises(ValueError):
            acp_api.resolve_workdir(workdir_invalido)
