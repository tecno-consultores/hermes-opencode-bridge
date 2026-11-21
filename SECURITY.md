# Política de seguridad

## Versiones soportadas

Solo la última versión publicada (rama `main` e imagen `sinfallas/hermes-opencode-bridge` con el
tag semver más reciente) recibe correcciones de seguridad.

## Reportar una vulnerabilidad

**No abra un issue público.** Use el aviso privado de GitHub
(*Security → Report a vulnerability*) o escriba a <sinfallas@gmail.com> con:

- descripción e impacto, versión/tag afectado,
- pasos para reproducir o prueba de concepto,
- mitigaciones conocidas.

Se acusará recibo en un máximo de 5 días hábiles y se coordinará la divulgación tras publicar la corrección.

## Modelo de amenazas y controles activos

Este puente permite que un agente LLM (Hermes) **ejecute código** a través de otro agente
(OpenCode). Es, por diseño, una capacidad de ejecución remota controlada. Los controles aplicados son:

| Riesgo | Control |
|---|---|
| Invocación no autorizada de `/mcp`, `/mcp/sse` o `/metrics` | `ACP_API_KEY` obligatorio por defecto en `/mcp`, `/mcp/sse` y `/metrics` (comparación en tiempo constante `hmac.compare_digest`). Sin clave válida se rechaza toda conexión. El flujo recomendado usa cabecera `Authorization: Bearer` sobre `/mcp`. |
| Exposición de puertos y socket en el host | `acp-orchestrator` (`127.0.0.1`), `opencode` (`OCBIND=127.0.0.1`) y `hermes` (`HBIND=127.0.0.1`) publican puertos solo en loopback por defecto. El montaje de `/var/run/docker.sock` en `hermes` está desactivado/comentado por defecto. Protección DNS-rebinding dinámica (`MCP_ALLOWED_HOSTS`) en `/mcp` y `/mcp/sse`. |
| Escape al host desde el puente vía Docker | El puente **nunca** monta `docker.sock`: usa `wollomatic/socket-proxy` en una red `internal` con lista blanca que solo autoriza `docker exec` sobre el contenedor `opencode`. |
| Escape de directorio (*path traversal*) o colisión en `/workspace` | El parámetro opcional `workdir` se normaliza con Unicode `NFKC`, rechaza caracteres de control y se confina bajo `OPENCODE_WORKSPACE` con `Path.resolve()` + `Path.is_relative_to()`, aplicando un `asyncio.Lock` exclusivo por directorio. |
| Acciones destructivas o acceso a secretos por OpenCode | Doble barrera en `session/request_permission`: (1) pre-filtro determinista *deny-fast* (`< 1 ms`, activo por defecto) contra `docker.sock`, `/etc/shadow`, claves SSH y borrado de raíz; (2) auditoría estructurada Hermes con política **fail-closed**. Jamás se concede `allow_always`. |
| Inyección de prompts en la auditoría | La acción se serializa sin `str.format`, se acota a `MAX_ACTION_CHARS`, se delimita en `<action>` y se escapan `<`/`>`. |
| Agotamiento de memoria, tuberías o denegación de servicio | `_read_loop` desacoplado de las auditorías HTTP, cota `MAX_OUTPUT_CHARS` (`200000`) sobre la salida multi-turno, límite `MAX_MCP_MESSAGE_BYTES` (`1 MiB`) en `POST /mcp/messages`, `OPENCODE_TASK_TIMEOUT`, `MAX_CONCURRENT_TASKS` y límites de RAM en Compose. |
| Cabeceras inseguras y cadena de suministro | Middleware ASGI con cabeceras OSHP (`X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Cache-Control: no-store`, `CSP`, supresión de `Server`), `X-Request-Id` saneado, GitHub Actions fijadas por SHA de 40 caracteres y generación de SBOM CycloneDX firmado. |

## Riesgos residuales aceptados

1. **Activación opcional de `/var/run/docker.sock` en `hermes`**: desactivado por defecto en `docker-compose.yml`. Si el operador decide descomentarlo para que Hermes administre contenedores directamente, asume privilegios equivalentes a `root` en el host.
2. **`docker exec` en `opencode` sin inspección profunda de cuerpo**: `socket-proxy` filtra endpoints de la API Docker, no el comando interno enviado a `opencode`. Proteja `ACP_API_KEY` y mantenga aislada la red `acp-docker-net`.
3. **La auditoría LLM complementa al contenedor, no lo sustituye**: el aislamiento primario lo proporcionan el contenedor sin privilegios, el sistema de archivos de solo lectura y el confinamiento de `/workspace`.
4. **Retrocompatibilidad `?token=` en `/mcp/sse`**: mantenida únicamente para clientes heredados; prefiera siempre Streamable HTTP (`/mcp`) con cabecera `Authorization: Bearer` en `~/.hermes/config.yaml`.
