# Estrategia de pruebas (`QA-11X` — Pirámide `FULL_11X`)

Todas las pruebas se ejecutan exclusivamente dentro de contenedores efímeros sin root (`docker-compose.qa.yml` — *Rule Zero*), usando `uv sync --frozen` contra `uv.lock` y ubicando entornos/cachés en `/tmp` para cero contaminación del árbol de trabajo en el host.

## Pirámide de Verificación

| Capa | Herramienta / Suite | Qué cubre | Umbral Obligatorio |
|---|---|---|---|
| Secretos e IaC | `scripts/verificar-secretos.sh`, `scripts/auditar-infra.sh`, Trivy | Fugas de credenciales (`fake-*`), configuración Docker/Compose y CVEs | `0` hallazgos HIGH/CRITICAL |
| Estática, tipos y complejidad | `ruff`, `mypy --strict`, `radon cc/mi`, `shellcheck`, `shfmt -i 2 -ci` | `acp_api.py`, `scripts/mutation_parallel.py`, `tests/`, `locustfile.py` y scripts Bash | `0` errores, Grado A (`CC <= 5`, `MI = A`) |
| SAST y suministro | `bandit`, `pip-audit`, `scripts/generar-sbom-cyclonedx.sh` | Análisis estático de seguridad, dependencias fijadas y SBOM CycloneDX (ECMA-424) | `0` vulnerabilidades |
| Unitarias Python y Bash | `pytest` + `pytest-asyncio`, `bats` + `kcov` (`tests/bash/*.bats`) | Pre-filtro *deny-fast*, Hermes, canal ACP no bloqueante, `workdir`, OSHP, `/metrics`, `mutation_parallel.py` y scripts Bash | Cobertura ≥ 95 % en Python (`99,5 %`) y Bash (`96,0 %`), `0` `pragma: no cover` |
| Contratos y SDK real | `tests/test_contratos.py`, `mcp.Client` en proceso (`tests/test_mcp_http.py`) | Tramas JSON-RPC/ACP exactas, esquema `delegar_a_opencode` (`instruction` + `workdir`) y transporte MCP 2.x | `100 %` en verde |
| BDD de caja negra | Karate Labs (`tests/bdd/api_test.feature`) | `/health`, cabeceras OSHP, `X-Request-Id`, `/metrics` (401/200), `/mcp` (`initialize`, `tools/list`, validación `workdir`) | `100 %` escenarios en verde |
| Mutación paralela | `scripts/mutation_parallel.py` (`mutmut` + `ThreadPoolExecutor`) | Eficacia real de las aserciones frente a mutantes sintácticos | MSI ≥ 80 % |
| Matriz multi-versión | `tox` (`/tmp/.tox`) | Compatibilidad en Python 3.10, 3.11, 3.12, 3.13 y 3.14 | `5/5` entornos en verde |
| Fuzzing OpenAPI | `schemathesis` (`ACP_ENABLE_DOCS=true` en `api` de QA) | Robustez de esquemas HTTP y códigos de estado | `0` fallos |
| DAST y Carga | OWASP ZAP (`zap.yaml`), `locust` (`locustfile.py`) | Escaneo dinámico pasivo/activo y concurrencia sobre `/health` y `/mcp` | `0` alertas altas / `0 %` errores |
| Integración real | `pytest -m integration` (`tests/test_integracion.py`) | Hermes real (`decision == "rejected"` ante acción destructiva) y OpenCode real en `acp-net` | Ejecución sobre stack vivo |

## Dobles de prueba

`tests/fakes.py` implementa `FakeOpenCode`, un agente ACP simulado sobre `asyncio.StreamReader` que responde al handshake (`initialize`, `session/new`), emite `session/update`, solicita `session/request_permission` con opciones reales (`allow_once`, `allow_always`, `reject_once`) y permite verificar que `_read_loop` continúa drenando `stdout` sin interbloqueos mientras la auditoría HTTP de Hermes permanece en vuelo.

## Reglas

- Toda modificación de código o esquemas sincroniza y re-ejecuta las suites unitarias, de contrato, BATS y Karate BDD afectadas (`QA-TEST-SYNC-01`).
- Las pruebas unitarias no acceden a red ni al daemon Docker; las de integración llevan el marcador `integration`.
- Las credenciales sintéticas de prueba llevan siempre prefijo `fake-*` (`>= 16` caracteres).
