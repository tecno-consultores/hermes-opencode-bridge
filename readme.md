# Hermes-OpenCode Bridge 🌉🤖

[![CI](https://github.com/tecno-consultores/hermes-opencode-bridge/actions/workflows/ci.yml/badge.svg)](https://github.com/tecno-consultores/hermes-opencode-bridge/actions/workflows/ci.yml) [![Ask DeepWiki](https://deepwiki.com/badge.svg)](https://deepwiki.com/tecno-consultores/hermes-opencode-bridge) [![Descargas de Docker](https://img.shields.io/docker/pulls/sinfallas/hermes-opencode-bridge?style=flat&logo=docker&color=blue)](https://hub.docker.com/r/sinfallas/hermes-opencode-bridge)

Esta imagen fue diseñada para trabajar dentro del proyecto: https://github.com/tecno-consultores/llm-lab

Microservicio FastAPI de módulo único (`acp_api.py`, Complejidad Ciclomática Grado A `CC <= 5`) que funciona como servidor **Model Context Protocol (MCP)** y puente hacia **OpenCode (agente worker)** mediante **Agent Client Protocol (ACP)**, para que **Hermes (agente manager)** le delegue tareas de programación y ejecución en terminal dentro de un entorno Dockerizado (`/workspace`), con una **doble capa de auditoría de seguridad** (*pre-filtro determinista deny-fast* + auditoría estructurada Hermes *fail-closed*).

> [!WARNING]
> Este servicio permite **ejecutar código** a través de un agente LLM. Lea [SECURITY.md](SECURITY.md)
> antes de desplegarlo y nunca lo exponga directamente a Internet.

## ✨ Características principales

* **MCP con dos transportes autenticados:** Streamable HTTP en `/mcp` con cabecera `Authorization: Bearer` (flujo principal recomendado) y SSE heredado en `/mcp/sse` (`Authorization: Bearer` o `?token=` por retrocompatibilidad). Ambos exigen `ACP_API_KEY`.
* **Herramienta `delegar_a_opencode` con aislamiento por `workdir`:** acepta `instruction` y un subdirectorio opcional `workdir` confinado estrictamente bajo `OPENCODE_WORKSPACE` (`NFKC` + `Path.resolve()`), aplicando un `asyncio.Lock` exclusivo por directorio (incluida la raíz `/workspace` por defecto) junto con el semáforo global `MAX_CONCURRENT_TASKS` en `app.state`.
* **ACP nativo sin bloqueos de tubería:** habla JSON-RPC por `stdio` con `opencode acp` mediante `docker exec` a través de `wollomatic/socket-proxy` (lista blanca exclusiva sobre `opencode`), despachando solicitudes del agente en tareas supervisadas y serializando escrituras sobre `stdin`.
* **Pre-filtro *deny-fast* + auditoría Hermes *fail-closed*:** bloquea en `< 1 ms` accesos evidentes a `docker.sock`, secretos del sistema (`/etc/shadow`, `~/.ssh/*`) o borrado de raíz antes de invocar al LLM (`ACP_PREFILTER_ENABLED=true`), y evalúa el resto con Hermes bajo JSON Schema estricto. Nunca se concede `allow_always`.
* **Retroalimentación multi-turno acotada:** las rondas sucesivas tras rechazos con sugerencia (`MAX_FEEDBACK_ROUNDS`) se unen con `"\n\n"` y se acotan por `MAX_OUTPUT_CHARS` (`200000` por defecto).
* **Observabilidad y endurecimiento HTTP (OSHP):** expone `/health` y `/metrics` en formato texto Prometheus nativo (protegido con `ACP_API_KEY` salvo `METRICS_PUBLIC=true`) e inyecta cabeceras OSHP (`nosniff`, `DENY`, `no-store`, `CSP`) y trazabilidad `X-Request-Id`.

## 🏗️ Flujo

```mermaid
sequenceDiagram
    participant H as Hermes
    participant B as Bridge (acp-orchestrator)
    participant P as socket-proxy
    participant O as OpenCode
    H->>B: POST /mcp (Bearer ACP_API_KEY, tools/call delegar_a_opencode)
    B->>P: docker exec -i opencode opencode acp
    P->>O: exec (única operación permitida)
    B->>O: ACP initialize, session/new (cwd=workdir), session/prompt
    O-->>B: session/request_permission (toolCall + options)
    B->>B: Pre-filtro determinista deny-fast (< 1 ms)
    B->>H: POST /v1/chat/completions (auditoría JSON Schema si no bloqueó pre-filtro)
    H-->>B: {"decision": "approved|rejected", "suggestion": "..."}
    B-->>O: outcome selected (allow_once / reject_once) o cancelled
    O-->>B: session/update (chunks) + stopReason
    B-->>H: CallToolResult con rondas unidas por "\n\n"
```

## 🚀 Instalación y despliegue

```bash
cp env.example .env && chmod 600 .env
# Edite .env: reemplace TODOS los CHANGE_ME (openssl rand -hex 32) y ajuste DOCKER_GID:
stat -c %g /var/run/docker.sock
docker compose --env-file .env --profile acp-orchestrator up -d
```

Por defecto, `acp-orchestrator` (`8000`), `opencode` (`OCBIND=127.0.0.1`) y `hermes` (`HBIND=127.0.0.1`) enlazan sus puertos únicamente en `127.0.0.1`, y el montaje de `/var/run/docker.sock` en `hermes` permanece comentado/desactivado salvo reactivación explícita.

### Variables de entorno del puente

| Variable | Por defecto | Descripción |
|---|---|---|
| `ACP_API_KEY` | — (obligatoria) | Token exigido en `/mcp`, `/mcp/sse` y `/metrics` (`Authorization: Bearer` o `?token=`). Sin ella se rechaza todo. |
| `ACP_PREFILTER_ENABLED` | `true` | Activa el pre-filtro determinista *deny-fast* antes de consultar a Hermes. |
| `HERMES_API_URL` | `http://hermes:8642/v1/chat/completions` | Endpoint OpenAI-compatible del auditor. |
| `HERMES_API_KEY` | vacío | Token Bearer para la API de Hermes. |
| `HERMES_MODEL` | `hermes` | Modelo enviado al auditor. |
| `HERMES_TIMEOUT` | `15` | Segundos máximos por auditoría HTTP (si expira, se rechaza). |
| `HERMES_SECURITY_PROMPT` | prompt interno | Prompt del auditor (`{accion}` opcional; vacío = prompt interno). |
| `DOCKER_HOST` | — | En compose: `tcp://socket-proxy:2375`. |
| `OPENCODE_CONTAINER` | `opencode` | Contenedor donde se ejecuta `opencode acp`. |
| `OPENCODE_WORKSPACE` | `/workspace` | Raíz confinada para las sesiones ACP y validación de `workdir`. |
| `OPENCODE_TASK_TIMEOUT` | `900` | Límite en segundos por tarea delegada. |
| `MAX_CONCURRENT_TASKS` | `1` | Tareas globales simultáneas de OpenCode (`app.state`). |
| `MAX_FEEDBACK_ROUNDS` | `3` | Re-prompts máximos tras rechazos del auditor. |
| `MAX_OUTPUT_CHARS` | `200000` | Cota máxima de caracteres acumulados en la salida multi-turno. |
| `MAX_MCP_MESSAGE_BYTES` | `1048576` | Límite en bytes para cuerpos enviados a `POST /mcp/messages`. |
| `METRICS_PUBLIC` | `false` | Si es `true`, permite consultar `/metrics` sin `ACP_API_KEY` en red interna/QA. |
| `MCP_ALLOWED_HOSTS` | `acp-orchestrator:*,localhost:*,127.0.0.1:*` | Protección DNS-rebinding dinámica en `/mcp` y `/mcp/sse`. |
| `ACP_ENABLE_DOCS` | `false` | Expone `/docs` y `/openapi.json` únicamente en QA/desarrollo. |
| `LOG_LEVEL` | `INFO` | `DEBUG` muestra instrucciones, sugerencias y `stderr` de OpenCode. |

## 🔌 Integración MCP recomendada (`~/.hermes/config.yaml`)

Registre el puente en `~/.hermes/config.yaml` empleando el transporte principal **Streamable HTTP (`/mcp`)** con cabecera `Authorization: Bearer` (evitando exponer el secreto en argumentos CLI o URLs):

```yaml
mcp_servers:
  acp-orchestrator:
    url: http://acp-orchestrator:8000/mcp
    headers:
      Authorization: "Bearer <ACP_API_KEY>"
```

*(El endpoint heredado `/mcp/sse` y `?token=` se conservan para clientes que aún no admitan cabeceras HTTP personalizadas).*

## 🧪 Verificación rápida de endpoints

```bash
# Salud pública y cabeceras OSHP
curl -sI http://127.0.0.1:8000/health
# Sin token => 401 en /mcp, /mcp/sse y /metrics
curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:8000/mcp
# Handshake MCP (Streamable HTTP) con token => 200 y serverInfo "acp-orchestrator"
curl -s -X POST http://127.0.0.1:8000/mcp \
  -H "Authorization: Bearer $ACP_API_KEY" \
  -H "Accept: application/json, text/event-stream" -H "Content-Type: application/json" \
  -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"curl","version":"1"}}}'
# Telemetría Prometheus autenticada
curl -s -H "Authorization: Bearer $ACP_API_KEY" http://127.0.0.1:8000/metrics
```

## 🛠️ Pruebas y aseguramiento de calidad (`QA-11X` / Rule Zero)

Todas las validaciones corren en contenedores efímeros sin root (`docker-compose.qa.yml` y `Makefile`) con `uv sync --frozen` y cachés en `/tmp`:

```bash
make qa-lint       # Secretos + Ruff + Mypy --strict + Radon Grado A + Bandit + pip-audit + ShellCheck/shfmt
make qa-unit       # Pytest (cobertura ramas >= 95 %) + BATS (scripts Bash)
make qa-contracts  # Contratos exactos ACP/MCP/HTTP y SDK mcp.Client en proceso
make qa-bdd        # Karate Labs BDD contra API efímera
make qa-mutation   # Mutmut en paralelo con ThreadPoolExecutor (MSI >= 80 %)
make qa-sbom       # SBOM CycloneDX JSON firmado (SHA-256)
make qa-dast       # OWASP ZAP DAST contra API efímera
make qa-perf       # Carga con Locust contra API efímera
make tox           # Matriz Python 3.10 a 3.14 en /tmp/.tox
make certify       # Puerta integral de certificación QA-11X (10/10)
make clean         # Saneamiento local sin sudo (fallback Alpine efímero)
```

## 📚 Documentación del proyecto

- [CHANGELOG.md](CHANGELOG.md): historial de cambios.
- [SECURITY.md](SECURITY.md): modelo de amenazas, controles STIG/OWASP y reporte de vulnerabilidades.
- [CONTRIBUTING.md](CONTRIBUTING.md): flujo de trabajo, versionado y requisitos de QA.
- [TESTING.md](TESTING.md): estrategia y pirámide de pruebas `FULL_11X`.

Obtener la imagen en Docker Hub: https://hub.docker.com/r/sinfallas/hermes-opencode-bridge

Copyright (C) 2026 Jesus Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores). Licencia [GPL-2.0-only](LICENSE).
