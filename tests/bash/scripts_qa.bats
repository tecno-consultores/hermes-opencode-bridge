#!/usr/bin/env bats
# SPDX-License-Identifier: GPL-2.0-only
# Pruebas BATS herméticas con cobertura kcov para limpieza.sh, scripts/limpieza.sh y scripts/qa.sh.

setup() {
  REPO_ROOT="$(cd "${BATS_TEST_DIRNAME}/../.." && pwd)"
  TEST_REPO="$(mktemp -d)"
  mkdir -p "${TEST_REPO}/mockbin" "${TEST_REPO}/graphify-out" "${TEST_REPO}/.agents"
  touch "${TEST_REPO}/fake_activate"

  for cmd in docker uv ruff mypy bandit pip-audit pytest python locust schemathesis uvx; do
    cat >"${TEST_REPO}/mockbin/${cmd}" <<'EOF'
#!/usr/bin/env bash
exit 0
EOF
    chmod +x "${TEST_REPO}/mockbin/${cmd}"
  done

  cat >"${TEST_REPO}/mockbin/radon" <<'EOF'
#!/usr/bin/env bash
if [ "$1" = "cc" ] && [ -n "${FAKE_RADON_CC_FAIL:-}" ]; then
  echo "acp_api.py - B (6)"
elif [ "$1" = "mi" ] && [ -n "${FAKE_RADON_MI_FAIL:-}" ]; then
  echo "acp_api.py - B (15.0)"
fi
exit 0
EOF
  chmod +x "${TEST_REPO}/mockbin/radon"

  export PATH="${TEST_REPO}/mockbin:${PATH}"
  export CLEANUP_WORKDIR="${TEST_REPO}"
  export QA_WORKDIR="${TEST_REPO}"
  export QA_VENV_ACTIVATE="${TEST_REPO}/fake_activate"
}

teardown() {
  rm -rf "${TEST_REPO}"
}

@test "limpieza.sh --help muestra el uso y termina con código 0" {
  run bash "${REPO_ROOT}/limpieza.sh" --help
  [ "$status" -eq 0 ]
  [[ "$output" == *"Uso: ./limpieza.sh"* ]]
}

@test "scripts/limpieza.sh elimina cachés preservando graphify-out y .qa-evidence.json" {
  mkdir -p "${TEST_REPO}/.tox" "${TEST_REPO}/reports" "${TEST_REPO}/graphify-out/cache"
  touch "${TEST_REPO}/.coverage" "${TEST_REPO}/graphify-out/graph.json" \
    "${TEST_REPO}/graphify-out/GRAPH_REPORT.md" "${TEST_REPO}/.agents/.qa-evidence.json"

  run bash "${REPO_ROOT}/scripts/limpieza.sh"
  [ "$status" -eq 0 ]
  [[ "$output" == *"Finalizado."* ]]
  [ ! -d "${TEST_REPO}/.tox" ]
  [ ! -d "${TEST_REPO}/reports" ]
  [ ! -f "${TEST_REPO}/.coverage" ]
  [ ! -d "${TEST_REPO}/graphify-out/cache" ]
  [ -f "${TEST_REPO}/graphify-out/graph.json" ]
  [ -f "${TEST_REPO}/graphify-out/GRAPH_REPORT.md" ]
  [ -f "${TEST_REPO}/.agents/.qa-evidence.json" ]
}

@test "limpieza.sh --deep --quiet purga .qa-evidence.json de forma silenciosa" {
  touch "${TEST_REPO}/.agents/.qa-evidence.json"
  run bash "${REPO_ROOT}/limpieza.sh" --deep --quiet
  [ "$status" -eq 0 ]
  [ -z "$output" ]
  [ ! -f "${TEST_REPO}/.agents/.qa-evidence.json" ]
}

@test "scripts/qa.sh ejecuta todas las fases válidas y valida puertas Radon" {
  for stage in tox lint unit contracts sast mutation load fuzz all; do
    run bash "${REPO_ROOT}/scripts/qa.sh" "${stage}"
    [ "$status" -eq 0 ]
  done

  FAKE_RADON_CC_FAIL=1 run bash "${REPO_ROOT}/scripts/qa.sh" lint
  [ "$status" -eq 1 ]
  [[ "$output" == *"Complejidad ciclomática superior a Grado A"* ]]

  FAKE_RADON_MI_FAIL=1 run bash "${REPO_ROOT}/scripts/qa.sh" lint
  [ "$status" -eq 1 ]
  [[ "$output" == *"Índice de mantenibilidad inferior a Grado A"* ]]
}

@test "scripts/qa.sh rechaza una fase desconocida con código 2" {
  run bash "${REPO_ROOT}/scripts/qa.sh" fase_inexistente
  [ "$status" -eq 2 ]
  [[ "$output" == *"Fase desconocida: fase_inexistente"* ]]
}
