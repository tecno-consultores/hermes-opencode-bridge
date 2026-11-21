# SPDX-License-Identifier: GPL-2.0-only
# Copyright (C) 2026 Jesus Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores)
# Atajos de QA (Estándar 11X): todo se ejecuta en contenedores efímeros sin root (Rule Zero).

PROJECT_DIR ?= $(CURDIR)
COMPOSE_FILE ?= docker-compose.qa.yml
HOST_UID ?= $(shell id -u)
HOST_GID ?= $(shell id -g)
export HOST_UID HOST_GID

QA := docker compose --project-directory "$(PROJECT_DIR)" -f "$(COMPOSE_FILE)"
RUN := $(QA) run --rm -T test ./scripts/qa.sh
RUN_BASH := $(QA) --profile bash run --rm -T qa-bash

.PHONY: lint unit contracts sast mutation tox load fuzz all ci clean \
        qa-lint qa-unit qa-contracts qa-bdd qa-mutation qa-perf qa-dast qa-sbom \
        qa-ci qa-all sync-governance certify qa-clean

# ------------------------------------------------------------------ Targets canónicos QA-11X
qa-lint: ## Secretos + Ruff + Mypy --strict + Radon Grado A + Bandit + pip-audit + ShellCheck/shfmt
	@[ ! -x ./scripts/verificar-secretos.sh ] || ./scripts/verificar-secretos.sh
	@$(RUN) lint
	@$(RUN) sast
	@$(RUN_BASH) bash -c 'shellcheck -x limpieza.sh scripts/limpieza.sh scripts/qa.sh && shfmt -i 2 -ci -d limpieza.sh scripts/limpieza.sh scripts/qa.sh'

qa-unit: ## Pytest (cobertura ramas >= 95 %) + suite BATS con cobertura kcov >= 95 %
	@$(RUN) unit
	@$(RUN_BASH) bash -c 'rm -rf coverage_report && kcov --include-path="/app" --exclude-pattern="/app/tests,/app/.agents" coverage_report bats tests/bash && grep -v "^<!DOCTYPE " coverage_report/bats/cobertura.xml > coverage_report/cobertura.xml'

qa-contracts: ## Contratos exactos ACP/MCP/HTTP y transporte SDK real en proceso
	@$(RUN) contracts

qa-bdd: ## Pruebas BDD de caja negra con Karate Labs contra API efímera
	@bash -c 'set -euo pipefail; trap "docker compose --project-directory \"$(PROJECT_DIR)\" -f \"$(COMPOSE_FILE)\" --profile bdd down -v --remove-orphans >/dev/null 2>&1 || true" EXIT; \
		docker compose --project-directory "$(PROJECT_DIR)" -f "$(COMPOSE_FILE)" up -d --wait api; \
		docker compose --project-directory "$(PROJECT_DIR)" -f "$(COMPOSE_FILE)" --profile bdd run --rm -T karatelabs mvn -B test'

qa-mutation: ## Mutmut en paralelo con puerta MSI >= 80 %
	@$(RUN) mutation

qa-perf: ## Carga y concurrencia con Locust contra la API efímera
	@bash -c 'set -euo pipefail; trap "docker compose --project-directory \"$(PROJECT_DIR)\" -f \"$(COMPOSE_FILE)\" down -v --remove-orphans >/dev/null 2>&1 || true" EXIT; \
		docker compose --project-directory "$(PROJECT_DIR)" -f "$(COMPOSE_FILE)" up -d --wait api; \
		docker compose --project-directory "$(PROJECT_DIR)" -f "$(COMPOSE_FILE)" run --rm -T test ./scripts/qa.sh load'

qa-dast: ## Auditoría dinámica DAST con OWASP ZAP contra la API efímera
	@mkdir -p "$(PROJECT_DIR)/reports"
	@bash -c 'set -euo pipefail; trap "docker compose --project-directory \"$(PROJECT_DIR)\" -f \"$(COMPOSE_FILE)\" --profile dast down -v --remove-orphans >/dev/null 2>&1 || true" EXIT; \
		docker compose --project-directory "$(PROJECT_DIR)" -f "$(COMPOSE_FILE)" up -d --wait api; \
		docker compose --project-directory "$(PROJECT_DIR)" -f "$(COMPOSE_FILE)" --profile dast run --rm -T zap sh -c "zap.sh -dir /tmp/.ZAP -cmd -autorun /zap/wrk/zap.yaml"'

qa-sbom: ## Genera SBOM CycloneDX JSON firmado con hash SHA-256
	@mkdir -p "$(PROJECT_DIR)/reports"
	@./scripts/generar-sbom-cyclonedx.sh reports/sbom.cdx.json

qa-ci: qa-lint qa-unit qa-contracts ## Paridad rápida pre-commit/CI

qa-all: qa-lint qa-unit qa-contracts qa-bdd qa-mutation ## Pirámide completa de verificación local

sync-governance: ## Valida invariantes documentales y gobernanza QA-11X en Docker
	@docker run --rm --network none -u "$(HOST_UID):$(HOST_GID)" -e HOME=/tmp -e PYTHONDONTWRITEBYTECODE=1 \
		-v "$(PROJECT_DIR):/app:ro" -w /app sinfallas/base-python-uv:3.15 \
		python3 .agents/scripts/verify_docs_invariants.py

certify: ## Ejecuta puerta de certificación local QA-11X
	@./.agents/scripts/certify_task_completion.sh

# ------------------------------------------------------------------ Alias cortos retrocompatibles
lint: qa-lint
unit: qa-unit
contracts: qa-contracts
sast: ## bandit + pip-audit
	@$(RUN) sast
mutation: qa-mutation
tox: ## matriz Python 3.10-3.14
	@$(RUN) tox
load: qa-perf
fuzz: ## schemathesis contra la API de QA
	@bash -c 'set -euo pipefail; trap "docker compose --project-directory \"$(PROJECT_DIR)\" -f \"$(COMPOSE_FILE)\" down -v --remove-orphans >/dev/null 2>&1 || true" EXIT; \
		docker compose --project-directory "$(PROJECT_DIR)" -f "$(COMPOSE_FILE)" up -d --wait api; \
		docker compose --project-directory "$(PROJECT_DIR)" -f "$(COMPOSE_FILE)" run --rm -T test ./scripts/qa.sh fuzz'
all: qa-lint qa-unit
ci: tox qa-lint qa-mutation
clean: ## artefactos locales y contenedores de QA
	@./limpieza.sh
qa-clean: clean
