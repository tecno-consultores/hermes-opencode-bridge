# SPDX-License-Identifier: GPL-2.0-only
"""Pruebas unitarias para el orquestador paralelo de mutación (`scripts/mutation_parallel.py`)."""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

_REPO_CANDIDATE = Path(__file__).resolve().parents[1]
if not (_REPO_CANDIDATE / "scripts").is_dir():
    sys.path.append(str(_REPO_CANDIDATE.parent))

from scripts import mutation_parallel as mp  # noqa: E402

pytestmark = pytest.mark.unit


class TestModelosYDescubrimiento:
    def test_totals_msi_y_acumulacion(self) -> None:
        totals = mp.Totals()
        assert totals.total == 0
        assert totals.msi == 0.0
        totals.add((8, 1, 2, 0, 1, 3))
        assert totals.total == 12
        # (killed=8 + timeout=2) / 12 = 83.33...
        assert totals.msi == pytest.approx(100.0 * 10 / 12)

    def test_mutable_functions_y_balance_lpt(self, tmp_path: Path) -> None:
        sample = tmp_path / "sample.py"
        sample.write_text(
            "X = 1\n"
            "def corta() -> int:\n"
            "    return 1\n\n"
            "async def mediana() -> int:\n"
            "    a = 1\n"
            "    b = 2\n"
            "    return a + b\n\n"
            "class Servicio:\n"
            "    VALOR = 0\n"
            "    def metodo(self) -> int:\n"
            "        x = 1\n"
            "        y = 2\n"
            "        z = 3\n"
            "        return x + y + z\n",
            encoding="utf-8",
        )
        found = mp.mutable_functions(sample)
        names = [name for name, _ in found]
        assert names == [
            "acp_api.x_corta__mutmut_*",
            "acp_api.x_mediana__mutmut_*",
            "acp_api.xǁServicioǁmetodo__mutmut_*",
        ]
        shards = mp.balance(found, 2)
        assert len(shards) == 2
        assert shards[0].patterns == ["acp_api.xǁServicioǁmetodo__mutmut_*"]
        assert set(shards[1].patterns) == {"acp_api.x_mediana__mutmut_*", "acp_api.x_corta__mutmut_*"}


class TestEjecucionYRecoleccion:
    def test_load_config_con_variables(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("MUTATION_SHARDS", "3")
        monkeypatch.setenv("MUTATION_CHILDREN", "6")
        monkeypatch.setenv("MUTATION_MIN_MSI", "85.5")
        cfg = mp.load_config()
        assert cfg.shards_wanted == 3
        assert cfg.children == 6
        assert cfg.min_msi == 85.5

        monkeypatch.setenv("MUTATION_SHARDS", "no-numerico")
        monkeypatch.setenv("MUTATION_CHILDREN", "")
        monkeypatch.setenv("MUTATION_MIN_MSI", "invalido")
        fallback_cfg = mp.load_config()
        assert fallback_cfg.shards_wanted == 1
        assert fallback_cfg.min_msi == 80.0

    def test_collect_exito_y_fallo_sin_progreso(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
        totals = mp.Totals()
        shard = mp.Shard(index=0, patterns=["acp_api.x_f__mutmut_*"], weight=5)
        assert mp.collect(shard, tmp_path, "salida sin marcadores", totals) is False
        assert "[shard 0] sin resultados" in capsys.readouterr().err

        fake_results = MagicMock(
            stdout="  acp_api.x_f__mutmut_1: survived\n  acp_api.x_g__mutmut_1: not checked\nlinea_irrelevante\n"
        )
        progress_out = "🎉 4 🫥 0  ⏰ 0  🤔 0  🙁 1  🔇 0\n🎉 9 🫥 0  ⏰ 0  🤔 0  🙁 1  🔇 0\n"
        with patch("scripts.mutation_parallel.subprocess.run", return_value=fake_results):
            assert mp.collect(shard, tmp_path, progress_out, totals) is True
        assert totals.killed == 9
        assert totals.survived == 1
        assert totals.pending == ["acp_api.x_f__mutmut_1: survived"]

    def test_launch_y_run_shards_paralelo(self, tmp_path: Path) -> None:
        empty_totals, empty_ok = mp.run_shards([], 2)
        assert empty_ok is False
        assert empty_totals.total == 0

        s0 = mp.Shard(index=0, patterns=["p0"], weight=4)
        s1 = mp.Shard(index=1, patterns=["p1"], weight=4)
        p0 = MagicMock()
        p0.communicate.return_value = ("🎉 5 🫥 0  ⏰ 0  🤔 0  🙁 0  🔇 0", "")
        p1 = MagicMock()
        p1.communicate.return_value = ("🎉 4 🫥 0  ⏰ 1  🤔 0  🙁 0  🔇 0", "")

        with (
            patch("scripts.mutation_parallel.shutil.copytree") as copytree,
            patch("scripts.mutation_parallel.subprocess.Popen", side_effect=[p0, p1]),
            patch("scripts.mutation_parallel.subprocess.run", return_value=MagicMock(stdout="")),
        ):
            totals, ok = mp.run_shards([s0, s1], 2)
        assert ok is True
        assert copytree.call_count == 2
        assert totals.killed == 9
        assert totals.timeout == 1
        assert totals.msi == 100.0

        # Si el lanzamiento de un shard posterior falla, el primer proceso no queda huérfano.
        orphan = MagicMock()
        orphan.poll.return_value = None
        with (
            patch("scripts.mutation_parallel.launch", side_effect=[orphan, OSError("disco lleno")]),
            pytest.raises(OSError, match="disco lleno"),
        ):
            mp.run_shards([s0, s1], 2)
        orphan.kill.assert_called_once()
        orphan.communicate.assert_called_once()

    def test_main_puerta_msi(self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
        monkeypatch.setenv("MUTATION_MIN_MSI", "90")
        good = mp.Totals(killed=9, survived=1, pending=["acp_api.x_a__mutmut_1: survived"])
        bad = mp.Totals(killed=7, survived=3)
        with (
            patch("scripts.mutation_parallel.mutable_functions", return_value=[("p", 5)]),
            patch("scripts.mutation_parallel.run_shards", return_value=(good, True)),
        ):
            assert mp.main() == 0
        assert "acp_api.x_a__mutmut_1: survived" in capsys.readouterr().out

        with (
            patch("scripts.mutation_parallel.mutable_functions", return_value=[("p", 5)]),
            patch("scripts.mutation_parallel.run_shards", return_value=(bad, True)),
        ):
            assert mp.main() == 1
