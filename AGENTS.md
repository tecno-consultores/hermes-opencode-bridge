# SPDX-License-Identifier: GPL-2.0-only
# Copyright (C) 2026 Jesus Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores)

# 🤖 AI Agent Directives & Technical Governance — hermes-opencode-bridge

<!-- QA_11X_MCP_CONNECTOR_START -->
## 🤖 Central QA 11X Skill & MCP Server Connector (`@sinfallas/mcp-qa-11x`)

> **OUTPUT LANGUAGE & HIGH-IQ TOKEN ECONOMY:** Interact and explain reasoning in the **user's prompt language**; write commit messages and human-facing docs matching the **existing language of `README.md` and `CHANGELOG.md`** (explicitly ignoring `AGENTS.md` and `.agents/**`, which remain in concise English for token economy; default to prompt language on empty repos). Apply *3-Tier Progressive Disclosure* (load global skill `references/*.md` and local `.agents/rules/domain_*.md` on-demand only), *Graphify AST-First & Windowed-Read-Second* (for ANY code/architecture Q&A or pre-change, query `graphify-out/graph.json` & `GRAPH_REPORT.md` via `inspect_ast_blast_radius` / `inspect_blast_radius.py` BEFORE `grep` or `read_file` with `StartLine`/`EndLine` 40–80 lines; never read full files `>150` lines blindly), *Zero Redundant Re-Read*, *Parallel Tool Batching*, and *Subagent Context Isolation* (`<=20` line summary return).

This project (`hermes-opencode-bridge`) enforces the **Level-11X Quality & DevSecOps Standard** (stacks: `fastapi, bash-scripts`).

1. **3-Path Proportional Execution (`DOCS_ONLY` vs. `MICRO_CHANGE` vs. `CODE_CHANGE` / `FULL_11X`):**
   - **`DOCS_ONLY` Fast-Path (ONLY `*.md` / `docs/` changed):** DO NOT run test suites (`run_ephemeral_qa`) and DO NOT rebuild AST graphs (`./scripts/actualizar-grafos-graphify.sh`). Only sync docs/`CHANGELOG.md`, run `certify_11x_gate`, and create a certified local `git commit` (NEVER run `git push` without explicit human authorization under `QA-GIT-GATE-01`).
   - **`MICRO_CHANGE` Surgical-Path (`<= 3` files, 0 new API/ORM changes, `LOW` AST Blast Radius `< 5` callers):** Use an inline 3-line plan, run `inspect_ast_blast_radius`, create/update affected existing unit, integration, and BDD tests (`QA-TEST-SYNC-01`), execute affected stack `run_ephemeral_qa` in Docker (**Rule Zero**), update stack AST graph, sync `CHANGELOG.md`, run `certify_11x_gate`, and create a certified local `git commit` (`QA-GIT-GATE-01`).
   - **`CODE_CHANGE` (`FULL_11X`) Architectural-Path (`> 3` files, new API/UI, ORM migrations, security, or `MED`/`HIGH` Blast Radius):** Execute all 11 steps below inside ephemeral Docker (**Rule Zero** — never run `pytest`, `vitest`, `npm`, `pnpm`, `uv`, or linters on host OS).
2. **Global Corporate Skills & MCP Tools (`@sinfallas/mcp-qa-11x`):** Consume the 11 modular global skills (`qa-11x-architect`, `qa-11x-devsecops-hardener`, `qa-11x-systematic-debugging`, `qa-11x-screenplay-builder`, `qa-11x-llm-evaluator`, `qa-11x-vibe-rescue`, `qa-11x-docker-certifier`, `docker-trivy-keydb-hardening`, `graphify-ast-navigator`, `refactoring-ui`, `tactical-patterns-11x`) without duplicating them in local `.agents/skills/`. Use `inspect_project_config`, `audit_test_pyramid_gaps`, `inspect_ast_blast_radius`, `audit_security_stig_owasp`, `run_ephemeral_qa` (`skip_if_docs_only: true` supported), `certify_11x_gate`, `clean_workspace_11x`, `reconcile_agents_governance`, `session_flight_recorder`, and `propose_skill_evolution_pr` (on QA-escape bug fixes, proactively include `💡 Oportunidad de Mejora Detectada para el Estándar QA 11X` and invoke `propose_skill_evolution_pr`).
3. **Mandatory 11-Step Execution & Closure Workflow (Non-Negotiable for Architectural Code Changes):**
   - **Step 1 (Plan):** Invoke `/plan` or plan artifact before modifying code.
   - **Step 2 (Atomic Flight Recorder):** Persist session state via `session_flight_recorder` (never manually edit projected `.agents/ACTIVE_TASK.md` `<= 40 lines`).
   - **Step 3 (AST Graph Q&A & Pre-Change):** Query `inspect_ast_blast_radius` (`inspect_blast_radius.py`); if `graphify-out/graph.json` is missing, create it first via `./scripts/actualizar-grafos-graphify.sh`.
   - **Step 4 (Governance & Cleanup):** Sync `AGENTS.md`, `.agents/`, `scripts/limpieza.sh`, and `.gitignore`.
   - **Step 5 (11X Tests, Co-Evolution `QA-TEST-SYNC-01` + Karate Labs):** Create new tests AND audit/update all affected pre-existing unit (`>= 95%` coverage), integration, BATS, and **Karate Labs BDD (`.feature`)** tests/counts/contracts (`QA-TEST-SYNC-01`).
   - **Step 6 (Full Suite Execution):** Run all suites in ephemeral Docker (`Rule Zero` / `run_ephemeral_qa`, 0 warnings).
   - **Step 7–9 (Docs, Changelog & Roadmap):** Sync `docs/specs/`, `README.md`, `TESTING.md`, `CHANGELOG.md`, and `ROADMAP.md`.
   - **Step 10 (Post-Change AST Graph):** Run `./scripts/actualizar-grafos-graphify.sh` (incremental per modified stack).
   - **Step 11 (Certify & Local Commit — `QA-GIT-GATE-01`):** Run `certify_11x_gate` and `clean_workspace_11x`, mark `.agents/ACTIVE_TASK.md` `CERTIFIED_CLEAN` via `session_flight_recorder` / `checkpoint_ctl.py` (suggest `/compact`), and create a certified local `git commit` (NEVER `git push` automatically).
<!-- QA_11X_MCP_CONNECTOR_END -->

## Project Invariants (hermes-opencode-bridge)

- Single module `acp_api.py` (`CC <= 5`, `MI >= A`); version lives ONLY in `__version__` (pyproject reads it dynamically).
- Security audit is **fail-closed**: optional deterministic *deny-fast* pre-filter (`ACP_PREFILTER_ENABLED=true` default) + Hermes JSON-schema audit; any Hermes error => `rejected`. Never grant ACP `allow_always`.
- ACP (OpenCode, stdio JSON-RPC): handle `session/request_permission` on supervised tasks without blocking `_read_loop`, serialize `stdin` writes via `asyncio.Lock`, join multi-turn responses with `"\n\n"` bounded by `MAX_OUTPUT_CHARS`, and re-prompt feedback only after the turn ends.
- Concurrency & workspace confinement: optional `workdir` in `delegar_a_opencode` validated under `OPENCODE_WORKSPACE` (`Path.resolve()` + `is_relative_to`) with per-directory `asyncio.Lock` and `MAX_CONCURRENT_TASKS` semaphore in `app.state`.
- MCP handlers use the `mcp` 2.x signature `(ctx, params)` via `Server(on_list_tools=..., on_call_tool=...)`; keep a real in-process `mcp.Client` test.
- `/mcp/sse`, `/mcp`, and `/metrics` (unless `METRICS_PUBLIC=true`) require `ACP_API_KEY`; OSHP security headers + `X-Request-Id` on all HTTP responses; the bridge never mounts `docker.sock` (socket-proxy allowlist: exec on `opencode` only).
- QA: `make qa-lint | qa-unit | qa-contracts | qa-bdd | qa-mutation | qa-sbom | certify` or `docker compose -f docker-compose.qa.yml run --rm -T test ./scripts/qa.sh <tox|lint|unit|sast|mutation>`; coverage >= 95% branch, no new `pragma: no cover`, `mypy --strict`, `Radon CC <= 5`.
- Human docs (`readme.md`, `CHANGELOG.md`, `SECURITY.md`, `CONTRIBUTING.md`, `TESTING.md`) are in Spanish.
