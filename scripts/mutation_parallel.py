#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
# Copyright (C) 2026 Jesus Palencia <sinfallas@gmail.com> (Creado en Tecno Consultores)
"""Pruebas de mutación en paralelo con puerta de calidad (MSI mínimo).

``mutmut`` ya lanza un proceso hijo (``fork``) por mutante, pero con el valor por
defecto (un hijo por CPU) los hijos pasan la mayor parte del tiempo esperando la
E/S simulada de las pruebas asíncronas. Este script:

- sobresuscribe la CPU (``2 x nproc`` hijos por defecto);
- opcionalmente reparte las funciones de ``acp_api.py`` en varios procesos
  ``mutmut`` independientes (*shards*), cada uno en una copia aislada del repositorio,
  drenando las tuberías ``stdout`` en paralelo con ``ThreadPoolExecutor``;
- agrega los resultados, lista los sobrevivientes y falla si el MSI es menor al mínimo.

Variables de entorno:

- ``MUTATION_SHARDS``: procesos mutmut independientes (por defecto 1).
- ``MUTATION_CHILDREN``: hijos por shard (por defecto ``2 * nproc // shards``).
- ``MUTATION_MIN_MSI``: MSI mínimo exigido en % (por defecto 80).
"""

from __future__ import annotations

import ast
import os
import re
import shutil
import subprocess  # nosec B404
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE = "acp_api.py"
MODULE = "acp_api"
COPY_IGNORE = shutil.ignore_patterns(
    "mutants",
    ".tox",
    ".nox",
    ".git",
    ".agents",
    "graphify-out",
    "opencode-workspace",
    "reports",
    "target",
    "__pycache__",
    "*.egg-info",
    ".*_cache",
)
PROGRESS = re.compile(r"🎉 (\d+) 🫥 (\d+)\s+⏰ (\d+)\s+🤔 (\d+)\s+🙁 (\d+)\s+🔇 (\d+)")
RESULT_LINE = re.compile(r"^\s*(\S+__mutmut_\d+): (.+)$")


@dataclass
class Shard:
    index: int
    patterns: list[str] = field(default_factory=list)
    weight: int = 0


@dataclass(frozen=True)
class MutationConfig:
    cpus: int
    shards_wanted: int
    children: int
    min_msi: float


@dataclass
class Totals:
    killed: int = 0
    no_tests: int = 0
    timeout: int = 0
    suspicious: int = 0
    survived: int = 0
    skipped: int = 0
    pending: list[str] = field(default_factory=list)

    def add(self, counts: tuple[int, ...]) -> None:
        self.killed += counts[0]
        self.no_tests += counts[1]
        self.timeout += counts[2]
        self.suspicious += counts[3]
        self.survived += counts[4]
        self.skipped += counts[5]

    @property
    def total(self) -> int:
        return self.killed + self.no_tests + self.timeout + self.suspicious + self.survived

    @property
    def msi(self) -> float:
        # Los timeouts cuentan como detectados (convención de Stryker); "sin tests" como no detectados.
        return 100.0 * (self.killed + self.timeout) / self.total if self.total else 0.0


def _size(node: ast.AST) -> int:
    return (getattr(node, "end_lineno", 0) or 0) - (getattr(node, "lineno", 0) or 0) + 1


def _method_patterns(cls_node: ast.ClassDef) -> list[tuple[str, int]]:
    return [
        (f"{MODULE}.xǁ{cls_node.name}ǁ{item.name}__mutmut_*", _size(item))
        for item in cls_node.body
        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
    ]


def _node_patterns(node: ast.stmt) -> list[tuple[str, int]]:
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        return [(f"{MODULE}.x_{node.name}__mutmut_*", _size(node))]
    if isinstance(node, ast.ClassDef):
        return _method_patterns(node)
    return []


def mutable_functions(source: Path) -> list[tuple[str, int]]:
    """Patrones mutmut (``x_func`` / ``xǁClaseǁmétodo``) con su tamaño en líneas."""
    tree = ast.parse(source.read_text(encoding="utf-8"))
    found: list[tuple[str, int]] = []
    for node in tree.body:
        found.extend(_node_patterns(node))
    return found


def balance(functions: list[tuple[str, int]], shards: int) -> list[Shard]:
    """Reparto voraz por tamaño (LPT) para equilibrar la carga entre shards."""
    buckets = [Shard(i) for i in range(max(1, shards))]
    for pattern, weight in sorted(functions, key=lambda f: f[1], reverse=True):
        target = min(buckets, key=lambda b: b.weight)
        target.patterns.append(pattern)
        target.weight += weight
    return [b for b in buckets if b.patterns]


def launch(shard: Shard, workdir: Path, children: int) -> subprocess.Popen[str]:
    shutil.copytree(ROOT, workdir, ignore=COPY_IGNORE)
    env = {**os.environ, "COVERAGE_FILE": str(workdir / ".coverage"), "PYTHONDONTWRITEBYTECODE": "1"}
    return subprocess.Popen(  # noqa: S603 # nosec B603, B607
        ["mutmut", "run", "--max-children", str(children), *shard.patterns],  # noqa: S607
        cwd=workdir,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )


def _parse_pending_line(line: str) -> str | None:
    match = RESULT_LINE.match(line)
    if match and match.group(2).strip() != "not checked":
        return f"{match.group(1)}: {match.group(2)}"
    return None


def _read_pending_mutants(workdir: Path) -> list[str]:
    results = subprocess.run(  # nosec B603, B607
        ["mutmut", "results"],  # noqa: S607
        cwd=workdir,
        capture_output=True,
        text=True,
        check=False,
    )
    parsed = (_parse_pending_line(line) for line in results.stdout.splitlines())
    return [entry for entry in parsed if entry is not None]


def collect(shard: Shard, workdir: Path, output: str, totals: Totals) -> bool:
    matches = PROGRESS.findall(output.replace("\r", "\n"))
    if not matches:
        print(f"[shard {shard.index}] sin resultados de mutmut:\n{output[-2000:]}", file=sys.stderr)
        return False
    totals.add(tuple(int(n) for n in matches[-1]))
    totals.pending.extend(_read_pending_mutants(workdir))
    return True


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    try:
        return int(raw) if raw else default
    except ValueError:
        return default


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name, "").strip()
    try:
        return float(raw) if raw else default
    except ValueError:
        return default


def load_config() -> MutationConfig:
    cpus = os.cpu_count() or 4
    shards_wanted = max(1, _env_int("MUTATION_SHARDS", 1))
    default_children = max(2, (2 * cpus) // shards_wanted)
    children = max(1, _env_int("MUTATION_CHILDREN", default_children))
    min_msi = _env_float("MUTATION_MIN_MSI", 80.0)
    return MutationConfig(cpus=cpus, shards_wanted=shards_wanted, children=children, min_msi=min_msi)


def _communicate_proc(item: tuple[Shard, Path, subprocess.Popen[str]]) -> tuple[Shard, Path, str]:
    shard, workdir, proc = item
    output, _ = proc.communicate()
    return shard, workdir, output


def _cleanup_procs(running: list[tuple[Shard, Path, subprocess.Popen[str]]]) -> None:
    for _, _, proc in running:
        if proc.poll() is None:
            proc.kill()
            proc.communicate()


def run_shards(shards: list[Shard], children: int) -> tuple[Totals, bool]:
    totals = Totals()
    if not shards:
        return totals, False
    base = Path(tempfile.mkdtemp(prefix="mutmut-shards-"))
    running: list[tuple[Shard, Path, subprocess.Popen[str]]] = []
    try:
        for shard in shards:
            wd = base / f"shard-{shard.index}"
            running.append((shard, wd, launch(shard, wd, children)))
        with ThreadPoolExecutor(max_workers=len(running)) as pool:
            drained = list(pool.map(_communicate_proc, running))
        outcomes = [collect(shard, wd, out, totals) for shard, wd, out in drained]
        return totals, all(outcomes)
    finally:
        _cleanup_procs(running)
        shutil.rmtree(base, ignore_errors=True)


def _print_summary(totals: Totals, elapsed: float, min_msi: float) -> None:
    print(
        f"\nTotal {totals.total} mutantes en {elapsed:.0f}s | 🎉 muertos {totals.killed} | ⏰ timeout {totals.timeout}"
        f" | 🙁 sobrevivientes {totals.survived} | 🫥 sin tests {totals.no_tests}"
        f" | 🤔 sospechosos {totals.suspicious} | 🔇 omitidos {totals.skipped}"
    )
    for line in sorted(totals.pending):
        print(f"    {line}")
    print(f"MSI: {totals.msi:.1f} % (mínimo {min_msi:.0f} %)")


def main() -> int:
    cfg = load_config()
    shards = balance(mutable_functions(ROOT / SOURCE), cfg.shards_wanted)
    print(f"Mutación paralela: {len(shards)} shards x {cfg.children} hijos ({cfg.cpus} CPU)")
    start = time.monotonic()
    totals, ok = run_shards(shards, cfg.children)
    _print_summary(totals, time.monotonic() - start, cfg.min_msi)
    return 0 if ok and totals.msi >= cfg.min_msi else 1


if __name__ == "__main__":
    sys.exit(main())
