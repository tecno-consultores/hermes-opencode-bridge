#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-only
# Copyright (C) 2026 Jesus Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores)
# Limpia artefactos locales de QA/build de ESTE repositorio sin requerir sudo (fallback Alpine efímero).

LC_ALL=C
set -euo pipefail

SCRIPT_DIR="${CLEANUP_WORKDIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)}"
cd "${SCRIPT_DIR}"

QUIET=false
DEEP_PRUNE=false
for arg in "$@"; do
  case "${arg}" in
    -q | --quiet) QUIET=true ;;
    --deep | --docker-prune) DEEP_PRUNE=true ;;
    -h | --help)
      echo "Uso: ./limpieza.sh [-q|--quiet] [--deep|--docker-prune]"
      exit 0
      ;;
  esac
done

if command -v docker >/dev/null 2>&1; then
  docker compose --profile "*" -f docker-compose.qa.yml down -v --remove-orphans >/dev/null 2>&1 ||
    docker compose -f docker-compose.qa.yml down -v --remove-orphans >/dev/null 2>&1 || true
fi

CURRENT_UID="$(id -u)"
CURRENT_GID="$(id -g)"

rm -f .coverage .coverage.* coverage.xml junit.xml \
  zap-report.html zap-report.json zap-report.xml zap-report.md \
  sbom.cyclonedx.json sbom.cyclonedx.json.sha256 sbom.cyclonedx.json.hmac \
  .Python ./*.log ./*.11x-backup 2>/dev/null || true

rm -rf .mutmut-cache .mypy_cache .pytest_cache .ruff_cache .tox .nox .hypothesis .schemathesis \
  .uv .cache .buildx-cache dist build mutants htmlcov coverage_report target tests/bdd/target \
  pacts reports prometheus_data .agents/tmp 2>/dev/null || true

if [ -d "graphify-out" ]; then
  find graphify-out/ -mindepth 1 -maxdepth 1 \
    ! -name 'GRAPH_REPORT.md' ! -name 'graph.html' ! -name 'graph.json' ! -name 'manifest.json' \
    -exec rm -rf {} + 2>/dev/null || true
fi

find . \( -name ".git" -o -name "node_modules" -o -name ".venv" -o -name "venv" \) -prune \
  -o -type d \( -name "__pycache__" -o -name "*.egg-info" \) -prune -exec rm -rf {} + 2>/dev/null || true
find . \( -name ".git" -o -name "node_modules" -o -name ".venv" -o -name "venv" \) -prune \
  -o -type f \( -name "*.py[cod]" -o -name "*\$py.class" \) -exec rm -f {} + 2>/dev/null || true

if command -v docker >/dev/null 2>&1; then
  docker run --rm --network none --security-opt=no-new-privileges:true \
    -v "${SCRIPT_DIR}:/work" \
    alpine:3.21@sha256:bc21487101ae47172509130ee1092cc273a831968d64b617776d1f69c81e42ab sh -c '
    rm -rf /work/.coverage /work/.coverage.* /work/coverage.xml /work/.mypy_cache /work/.pytest_cache \
      /work/.ruff_cache /work/.hypothesis /work/.schemathesis /work/.tox /work/.nox \
      /work/htmlcov /work/mutants /work/.mutmut-cache /work/target /work/tests/bdd/target \
      /work/dist /work/build /work/pacts /work/reports /work/prometheus_data 2>/dev/null || true
    find /work \( -name ".git" -o -name "node_modules" -o -name ".venv" -o -name "venv" \) -prune \
      -o -type d \( -name "__pycache__" -o -name "*.egg-info" \) -prune -exec rm -rf {} + 2>/dev/null || true
    find /work \( -name ".git" -o -name "node_modules" -o -name ".venv" -o -name "venv" \) -prune \
      -o \( -user 0 -o -user 10001 -o ! -user "$1" -o ! -group "$2" \) -exec chown -h "$1:$2" {} + 2>/dev/null || true
  ' _ "${CURRENT_UID}" "${CURRENT_GID}" >/dev/null 2>&1 || true
fi

if [ "${DEEP_PRUNE}" = true ]; then
  rm -rf .venv venv .agents/backups .agents/proposals .agents/.qa-evidence.json .agents/.cache 2>/dev/null || true
fi

if [ "${QUIET}" = false ]; then
  echo "Finalizado."
fi
