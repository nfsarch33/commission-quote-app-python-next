#!/usr/bin/env python3
"""Deterministic AI-coding CI guardrails across Python backend and Next.js frontend.

Checks:
1. OpenAPI codegen drift (contracts/openapi.yaml === frontend/src/generated/openapi.ts)
2. Zero forbidden check suppressions, placeholders, or debug leftovers in production source
3. Zero unconditionally skipped or focused tests
4. Strict browser secret-boundary check on frontend source and built static assets
"""

from __future__ import annotations

import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"
BACKEND = ROOT / "backend"

MAX_PRAGMA_NO_COVER = 5


def _iter_files(base: Path, suffixes: tuple[str, ...], *, skip_next: bool = True) -> list[Path]:
    if not base.exists():
        return []
    skip_dirs = {"node_modules", "coverage", ".venv", "__pycache__", "generated"}
    if skip_next:
        skip_dirs.add(".next")
    results: list[Path] = []
    for path in base.rglob("*"):
        if any(part in skip_dirs for part in path.parts):
            continue
        if path.is_file() and path.suffix in suffixes:
            results.append(path)
    return sorted(results)


def check_openapi_codegen_drift(failures: list[str]) -> None:
    cli = FRONTEND / "node_modules" / "openapi-typescript" / "bin" / "cli.js"
    spec = ROOT / "contracts" / "openapi.yaml"
    committed = FRONTEND / "src" / "generated" / "openapi.ts"

    if not cli.exists():
        failures.append("Missing frontend/node_modules/openapi-typescript — run `npm ci` in frontend/.")
        return
    if not committed.exists():
        failures.append("Missing frontend/src/generated/openapi.ts — run `npm run codegen` in frontend/.")
        return

    with tempfile.TemporaryDirectory(prefix="pynext-openapi-") as tmp:
        out_path = Path(tmp) / "openapi.ts"
        subprocess.run(
            ["node", str(cli), str(spec), "-o", str(out_path)],
            check=True,
            capture_output=True,
            text=True,
        )
        expected = out_path.read_text(encoding="utf-8").replace("\r\n", "\n")
        actual = committed.read_text(encoding="utf-8").replace("\r\n", "\n")
        if actual != expected:
            failures.append(
                "OpenAPI codegen drift: frontend/src/generated/openapi.ts does not match "
                "contracts/openapi.yaml — run `npm run codegen` in frontend/."
            )


def check_production_source(failures: list[str]) -> tuple[int, int]:
    py_files = _iter_files(BACKEND / "app", (".py",))
    ts_files = [
        p
        for p in _iter_files(FRONTEND / "src", (".ts", ".tsx"))
        if not re.search(r"\.test\.tsx?$", p.name)
    ]

    forbidden_py = [
        (re.compile(r"#\s*type:\s*ignore"), "mypy `# type: ignore` suppression"),
        (re.compile(r"#\s*noqa\s*$"), "blanket `# noqa` without specific rule code"),
        (re.compile(r"\b(?:TODO|FIXME|XXX)\b"), "unresolved placeholder comment"),
        (re.compile(r"\bNotImplementedError\b"), "NotImplementedError stub"),
    ]
    pragma_count = 0
    for path in py_files:
        rel = path.relative_to(ROOT)
        text = path.read_text(encoding="utf-8")
        pragma_count += len(re.findall(r"pragma:\s*no cover", text))
        for line_no, line in enumerate(text.splitlines(), 1):
            for pattern, label in forbidden_py:
                if pattern.search(line):
                    failures.append(f"{rel}:{line_no}: contains forbidden {label}")

    if pragma_count > MAX_PRAGMA_NO_COVER:
        failures.append(
            f"backend/app/: {pragma_count} `# pragma: no cover` markers exceed limit ({MAX_PRAGMA_NO_COVER})"
        )

    forbidden_ts = [
        (re.compile(r"@ts-ignore|@ts-nocheck|@ts-expect-error"), "TypeScript suppression directive"),
        (re.compile(r"eslint-disable"), "ESLint suppression directive"),
        (re.compile(r"\b(?:TODO|FIXME|XXX)\b"), "unresolved placeholder comment"),
        (re.compile(r"\bdebugger\b"), "debugger statement"),
        (re.compile(r"\bconsole\.log\("), "console.log() in frontend production code"),
    ]
    for path in ts_files:
        rel = path.relative_to(ROOT)
        text = path.read_text(encoding="utf-8")
        for pattern, label in forbidden_ts:
            if pattern.search(text):
                failures.append(f"{rel}: contains forbidden {label}")

    return len(py_files), len(ts_files)


def check_tests_not_skipped(failures: list[str]) -> int:
    py_tests = _iter_files(BACKEND / "tests", (".py",))
    ts_tests = [
        p
        for p in _iter_files(FRONTEND / "src", (".ts", ".tsx"))
        if re.search(r"\.test\.tsx?$", p.name)
    ] + _iter_files(FRONTEND / "e2e", (".ts", ".tsx"))

    for path in py_tests:
        rel = path.relative_to(ROOT)
        text = path.read_text(encoding="utf-8")
        if re.search(r"@pytest\.mark\.skip\b|pytest\.skip\(", text):
            failures.append(f"{rel}: contains unconditional pytest skip")

    ts_forbidden = re.compile(r"\b(?:it|test|describe)\.(?:skip|only)\(|\b(?:xit|xdescribe|fit|fdescribe)\(")
    for path in ts_tests:
        rel = path.relative_to(ROOT)
        text = path.read_text(encoding="utf-8")
        if ts_forbidden.search(text):
            failures.append(f"{rel}: contains skipped or focused test")

    return len(py_tests) + len(ts_tests)


def check_browser_bundle_boundary(failures: list[str]) -> int:
    client_files = [
        p
        for p in (
            _iter_files(FRONTEND / "src" / "components", (".ts", ".tsx"))
            + _iter_files(FRONTEND / "src" / "lib", (".ts", ".tsx"))
        )
        if not re.search(r"\.test\.tsx?$", p.name)
    ]
    static_files = _iter_files(FRONTEND / ".next" / "static", (".js", ".css"), skip_next=False)
    leak_re = re.compile(r"VENDOR_API_KEY|VENDOR_BASE_URL|NEXT_PUBLIC_VENDOR|/v1/commission-quotes|['\"]api-key['\"]")
    for path in [*client_files, *static_files]:
        rel = path.relative_to(ROOT)
        text = path.read_text(encoding="utf-8", errors="ignore")
        if leak_re.search(text):
            failures.append(f"{rel}: client/static asset references server-only vendor secret or endpoint")
    return len(static_files)


def main() -> int:
    failures: list[str] = []
    check_openapi_codegen_drift(failures)
    py_count, ts_count = check_production_source(failures)
    test_count = check_tests_not_skipped(failures)
    static_count = check_browser_bundle_boundary(failures)

    if failures:
        print("AI-coding guardrails FAILED:", file=sys.stderr)
        for item in failures:
            print(f"  - {item}", file=sys.stderr)
        return 1

    print(
        "AI-coding guardrails PASSED "
        f"(OpenAPI codegen synced, {py_count} backend + {ts_count} frontend prod files clean, "
        f"{test_count} test files clean, {static_count} built static assets clean)."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
