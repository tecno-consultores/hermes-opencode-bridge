#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
# Copyright (C) 2026 Jesus Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores)
# Fases de QA dentro del contenedor efímero sin root (docker-compose.qa.yml). Uso:
#   docker compose -f docker-compose.qa.yml run --rm -T test ./scripts/qa.sh <fase>
# Fases: tox | lint | unit | contracts | sast | mutation | load | fuzz | all

set -euo pipefail

cd "${QA_WORKDIR:-$(dirname "$0")/..}"
export COVERAGE_FILE=/tmp/.coverage
export MYPY_CACHE_DIR=/tmp/.mypy_cache
export RUFF_CACHE_DIR=/tmp/.ruff_cache
export HYPOTHESIS_STORAGE_DIRECTORY=/tmp/.hypothesis
export PYTHONDONTWRITEBYTECODE=1
export UV_PROJECT_ENVIRONMENT=/tmp/venv
API_URL="${API_URL:-http://api:8000}"
VENV_ACTIVATE="${QA_VENV_ACTIVATE:-/tmp/venv/bin/activate}"

venv() {
  # Sincroniza exactamente las versiones con hashes bloqueados en uv.lock (paridad 1:1 con producción).
  uv sync --frozen --extra dev -q
  # shellcheck disable=SC1090,SC1091
  source "${VENV_ACTIVATE}"
}

fase_lint() {
  venv
  ruff check acp_api.py tests/ locustfile.py scripts/
  ruff format --check acp_api.py tests/ locustfile.py scripts/
  mypy --strict --cache-dir=/tmp/.mypy_cache acp_api.py scripts/mutation_parallel.py tests/
  local cc_out="" mi_out=""
  cc_out="$(radon cc --min B -s acp_api.py scripts/mutation_parallel.py)"
  if [ -n "${cc_out}" ]; then
    echo "ERROR: Complejidad ciclomática superior a Grado A (CC <= 5):" >&2
    echo "${cc_out}" >&2
    exit 1
  fi
  mi_out="$(radon mi --min B -s acp_api.py scripts/mutation_parallel.py)"
  if [ -n "${mi_out}" ]; then
    echo "ERROR: Índice de mantenibilidad inferior a Grado A:" >&2
    echo "${mi_out}" >&2
    exit 1
  fi
}

fase_unit() {
  venv
  mkdir -p .agents/.cache/coverage && chmod 700 .agents/.cache
  pytest --import-mode=importlib -p no:cacheprovider --cov --cov-fail-under=95 \
    --cov-report=term-missing --cov-report=xml:/app/.agents/.cache/coverage/python.xml
}

fase_contracts() {
  venv
  pytest --import-mode=importlib -p no:cacheprovider --no-cov tests/test_contratos.py tests/test_mcp_http.py
}

fase_sast() {
  venv
  bandit -q -r acp_api.py scripts/mutation_parallel.py
  pip-audit --skip-editable
}

fase_mutation() {
  venv
  python scripts/mutation_parallel.py
}

fase_load() {
  venv
  locust -f locustfile.py --headless -u 100 -r 10 -t 1m --host "${API_URL}"
}

fase_fuzz() {
  venv
  schemathesis run "${API_URL}/openapi.json" \
    -H "Authorization: Bearer ${ACP_API_KEY:-}" \
    --exclude-checks positive_data_acceptance
}

fase_tox() {
  uvx --with tox-uv tox --workdir /tmp/.tox
}

fase_bats() {
  local kcov_tmp="${QA_KCOV_TMP:-/tmp}"
  local kcov_out="${QA_KCOV_OUT:-/tmp/kcov-out}"
  cat >"${kcov_tmp}/kcov-env.sh" <<'EOF'
if [ -n "${KCOV_BASH_XTRACEFD:-}" ] && [[ "${0:-}" == /app/* ]]; then
  PS4='kcov@${BASH_SOURCE}@${LINENO}@'
  BASH_XTRACEFD="${KCOV_BASH_XTRACEFD}"
  set -x
fi
EOF
  printf '#!/usr/bin/env bash\nexport BASH_ENV="%s/kcov-env.sh"\nexec bats tests/bash\n' "${kcov_tmp}" >"${kcov_tmp}/run-bats.sh"
  chmod +x "${kcov_tmp}/run-bats.sh"
  rm -rf "${kcov_out}"
  kcov --bash-dont-parse-binary-dir --bash-parse-files-in-dir=/app \
    --include-path=/app/limpieza.sh,/app/scripts/limpieza.sh,/app/scripts/qa.sh \
    "${kcov_out}" "${kcov_tmp}/run-bats.sh"
  mkdir -p .agents/.cache/coverage && chmod 700 .agents/.cache
  grep -v '^<!DOCTYPE ' "${kcov_out}/run-bats.sh/cobertura.xml" >.agents/.cache/coverage/bash.xml
  python3 -c 'import json, pathlib, sys; pct = float(json.loads(pathlib.Path(sys.argv[1]).read_text())["percent_covered"]); print(f"Cobertura kcov: {pct:.2f}% (umbral >= 95.0%)"); sys.exit(0 if pct >= 95.0 else 1)' \
    "${kcov_out}/run-bats.sh/coverage.json"
}

case "${1:-tox}" in
  tox) fase_tox ;;
  lint) fase_lint ;;
  unit) fase_unit ;;
  bats) fase_bats ;;
  contracts) fase_contracts ;;
  sast) fase_sast ;;
  mutation) fase_mutation ;;
  load) fase_load ;;
  fuzz) fase_fuzz ;;
  all) fase_lint && fase_unit && fase_sast ;;
  *)
    echo "Fase desconocida: $1 (tox|lint|unit|bats|contracts|sast|mutation|load|fuzz|all)" >&2
    exit 2
    ;;
esac
