#!/usr/bin/env python3
"""Cross-stack CI mutation smoke gate (4 Python backend + 4 Next.js frontend mutants).

Injects one targeted mutant at a time, asserts a concrete test failure, and
guarantees original source restoration in `finally`.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class Mutant:
    mutant_id: str
    file_path: Path
    old: str
    new: str
    cwd: Path
    cmd: list[str]
    fail_marker: re.Pattern[str]


MUTANTS: tuple[Mutant, ...] = (
    # --- Python FastAPI Backend ---
    Mutant(
        mutant_id="BE-M1-auth-bypass",
        file_path=ROOT / "backend" / "app" / "vendor.py",
        old="return hmac.compare_digest(_sha256_digest(provided), _sha256_digest(expected))",
        new="return True",
        cwd=ROOT / "backend",
        cmd=["uv", "run", "pytest", "-o", "addopts=", "tests/test_vendor.py", "-q"],
        fail_marker=re.compile(r"\d+ failed|FAILED "),
    ),
    Mutant(
        mutant_id="BE-M2-retry-4xx",
        file_path=ROOT / "backend" / "app" / "vendor_client.py",
        old="RETRYABLE_STATUSES: frozenset[int] = frozenset({408, 409, 429, 500, 502, 503, 504})",
        new="RETRYABLE_STATUSES: frozenset[int] = frozenset({401, 408, 409, 429, 500, 502, 503, 504})",
        cwd=ROOT / "backend",
        cmd=["uv", "run", "pytest", "-o", "addopts=", "tests/test_vendor_client.py", "-q"],
        fail_marker=re.compile(r"\d+ failed|FAILED "),
    ),
    Mutant(
        mutant_id="BE-M3-idempotency-key-regen",
        file_path=ROOT / "backend" / "app" / "vendor_client.py",
        old="idempotency_key = self._uuid_gen()",
        new="idempotency_key = ''  # mutated",
        cwd=ROOT / "backend",
        cmd=["uv", "run", "pytest", "-o", "addopts=", "tests/test_vendor_client.py", "-q"],
        fail_marker=re.compile(r"\d+ failed|FAILED "),
    ),
    Mutant(
        mutant_id="BE-M4-half-up-rounding",
        file_path=ROOT / "backend" / "app" / "contracts.py",
        old="commission_cents = (amount_cents * bps + 5_000) // 10_000",
        new="commission_cents = (amount_cents * bps) // 10_000",
        cwd=ROOT / "backend",
        cmd=["uv", "run", "pytest", "-o", "addopts=", "tests/test_contracts.py", "-q"],
        fail_marker=re.compile(r"\d+ failed|FAILED "),
    ),
    # --- Next.js Frontend ---
    Mutant(
        mutant_id="FE-M1-decimal-precision",
        file_path=ROOT / "frontend" / "src" / "lib" / "validation.ts",
        old="(value) => decimalPlaces(value) <= LOAN_AMOUNT_MAX_DECIMAL_PLACES,",
        new="(value) => decimalPlaces(value) < LOAN_AMOUNT_MAX_DECIMAL_PLACES,",
        cwd=ROOT / "frontend",
        cmd=["npx", "vitest", "run", "src/lib/validation.test.ts", "--no-color"],
        fail_marker=re.compile(r"FAIL\s+.*AssertionError|AssertionError:", re.S),
    ),
    Mutant(
        mutant_id="FE-M2-timeout-classification",
        file_path=ROOT / "frontend" / "src" / "lib" / "api.ts",
        old='(error as { name?: unknown }).name === "TimeoutError"',
        new="false",
        cwd=ROOT / "frontend",
        cmd=["npx", "vitest", "run", "src/lib/api.test.ts", "--no-color"],
        fail_marker=re.compile(r"FAIL\s+.*AssertionError|AssertionError:", re.S),
    ),
    Mutant(
        mutant_id="FE-M3-proxy-redirect-error",
        file_path=ROOT / "frontend" / "src" / "app" / "api" / "quotes" / "route.ts",
        old='redirect: "error",',
        new='redirect: "follow",',
        cwd=ROOT / "frontend",
        cmd=["npx", "vitest", "run", "src/app/api/quotes/route.test.ts", "--no-color"],
        fail_marker=re.compile(r"FAIL\s+.*AssertionError|AssertionError:", re.S),
    ),
    Mutant(
        mutant_id="FE-M4-proxy-timeout-504",
        file_path=ROOT / "frontend" / "src" / "app" / "api" / "quotes" / "route.ts",
        old='return errorResponse(\n        504,\n        "UPSTREAM_TIMEOUT",',
        new='return errorResponse(\n        503,\n        "UPSTREAM_TIMEOUT",',
        cwd=ROOT / "frontend",
        cmd=["npx", "vitest", "run", "src/app/api/quotes/route.test.ts", "--no-color"],
        fail_marker=re.compile(r"FAIL\s+.*AssertionError|AssertionError:", re.S),
    ),
)


def main() -> int:
    survived = 0
    use_shell = os.name == "nt"
    for mutant in MUTANTS:
        original = mutant.file_path.read_text(encoding="utf-8")
        normalized = original.replace("\r\n", "\n")
        if mutant.old not in normalized:
            print(
                f"Mutation gate setup error: pattern not found for {mutant.mutant_id} in {mutant.file_path}",
                file=sys.stderr,
            )
            return 1

        mutated = normalized.replace(mutant.old, mutant.new, 1)
        mutant.file_path.write_text(mutated, encoding="utf-8", newline="\n")
        try:
            proc = subprocess.run(
                " ".join(mutant.cmd) if use_shell else mutant.cmd,
                cwd=mutant.cwd,
                shell=use_shell,
                capture_output=True,
                text=True,
            )
            combined = f"{proc.stdout}\n{proc.stderr}"
            killed = proc.returncode != 0 and bool(mutant.fail_marker.search(combined))
            if not killed:
                print(f"SURVIVED: {mutant.mutant_id}", file=sys.stderr)
                survived += 1
            else:
                summary_line = next(
                    (
                        line.strip()
                        for line in combined.splitlines()
                        if re.search(r"FAILED |AssertionError:", line)
                    ),
                    "test failed",
                )
                print(f"KILLED {mutant.mutant_id}: {summary_line}")
        finally:
            mutant.file_path.write_text(original, encoding="utf-8", newline="")

    if survived:
        print(f"Mutation gate FAILED: {survived}/{len(MUTANTS)} mutant(s) survived.", file=sys.stderr)
        return 1

    print(f"Mutation gate PASSED: {len(MUTANTS)}/{len(MUTANTS)} cross-stack mutants killed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
