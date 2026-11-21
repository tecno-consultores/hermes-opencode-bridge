# SPDX-License-Identifier: GPL-2.0-only
"""Fixtures globales de la suite."""

from __future__ import annotations

from collections.abc import Iterator

import pytest

import acp_api


@pytest.fixture(autouse=True)
def entorno_limpio(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Aísla cada prueba de las variables del host y del estado global."""
    for name in (
        "HERMES_API_URL",
        "HERMES_API_KEY",
        "HERMES_SECURITY_PROMPT",
        "HERMES_MODEL",
        "HERMES_TIMEOUT",
        "ACP_PREFILTER_ENABLED",
        "OPENCODE_CONTAINER",
        "OPENCODE_WORKSPACE",
        "OPENCODE_TASK_TIMEOUT",
        "MAX_FEEDBACK_ROUNDS",
        "MAX_CONCURRENT_TASKS",
        "MAX_OUTPUT_CHARS",
        "MAX_MCP_MESSAGE_BYTES",
        "MCP_ALLOWED_HOSTS",
        "ACP_ENABLE_DOCS",
        "METRICS_PUBLIC",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("ACP_API_KEY", "fake-token-prueba-0123456789abcdef")
    acp_api._task_semaphore = None
    acp_api._task_semaphore_loop = None
    acp_api._fallback_workdir_locks.clear()
    acp_api._default_metrics = acp_api.MetricsCollector()
    yield
    acp_api._task_semaphore = None
    acp_api._task_semaphore_loop = None
    acp_api._fallback_workdir_locks.clear()
    acp_api._default_metrics = acp_api.MetricsCollector()
