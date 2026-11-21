# SPDX-License-Identifier: GPL-2.0-only
# Copyright (C) 2026 Jesus Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores)

Feature: Validación BDD de Caja Negra del puente MCP/ACP hermes-opencode-bridge

  Background:
    * def envBaseUrl = java.lang.System.getenv('API_BASE_URL')
    * def apiToken = java.lang.System.getenv('ACP_API_KEY') || 'fake-acp-token-0123456789abcdef'
    * def bearerToken = 'Bearer ' + apiToken
    * url karate.properties['api.base.url'] || envBaseUrl || 'http://api:8000'
    * def mcpHeaders = { Authorization: '#(bearerToken)', Accept: 'application/json, text/event-stream', 'Content-Type': 'application/json' }

  Scenario: 1. Sonda /health pública devuelve estado ok y cabeceras de endurecimiento OSHP
    Given path '/health'
    And header X-Request-Id = 'bdd-trace-health-001'
    When method get
    Then status 200
    And match response.status == 'ok'
    And match response.version == '#string'
    And match responseHeaders['x-content-type-options'][0] == 'nosniff'
    And match responseHeaders['x-frame-options'][0] == 'DENY'
    And match responseHeaders['cache-control'][0] == 'no-store'
    And match responseHeaders['x-request-id'][0] == 'bdd-trace-health-001'

  Scenario: 2. Telemetría /metrics exige ACP_API_KEY por defecto y expone formato Prometheus autenticado
    Given path '/metrics'
    When method get
    Then status 401
    And match response.detail == 'Unauthorized'

    Given path '/metrics'
    And header Authorization = 'Bearer ' + apiToken
    When method get
    Then status 200
    And match response contains 'http_requests_total'
    And match response contains 'acp_tasks_in_flight'

  Scenario: 3. Endpoints MCP rechazan acceso sin credenciales con HTTP 401
    Given path '/mcp'
    When method get
    Then status 401
    And match response.detail == 'Unauthorized'

    Given path '/mcp/sse'
    When method get
    Then status 401
    And match response.detail == 'Unauthorized'

  Scenario: 4. Método HEAD sobre /mcp/sse autenticado devuelve HTTP 405 Method Not Allowed
    Given path '/mcp/sse'
    And header Authorization = 'Bearer ' + apiToken
    When method head
    Then status 405

  Scenario: 5. Handshake MCP Streamable HTTP (/mcp) autenticado devuelve serverInfo acp-orchestrator
    Given path '/mcp'
    And headers mcpHeaders
    And request
      """
      {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
          "protocolVersion": "2025-06-18",
          "capabilities": {},
          "clientInfo": { "name": "karate-bdd", "version": "1.0" }
        }
      }
      """
    When method post
    Then status 200
    And match response contains 'acp-orchestrator'

  Scenario: 6. Listado de herramientas MCP (/mcp) expone delegar_a_opencode con parámetro opcional workdir
    Given path '/mcp'
    And headers mcpHeaders
    And request { "jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {} }
    When method post
    Then status 200
    And match response contains 'delegar_a_opencode'
    And match response contains 'workdir'

  Scenario: 7. Invocación MCP con workdir fuera de /workspace se rechaza preventivamente como isError
    Given path '/mcp'
    And headers mcpHeaders
    And request
      """
      {
        "jsonrpc": "2.0",
        "id": 3,
        "method": "tools/call",
        "params": {
          "name": "delegar_a_opencode",
          "arguments": { "instruction": "listar archivos", "workdir": "../etc" }
        }
      }
      """
    When method post
    Then status 200
    And match response contains 'escapa'
