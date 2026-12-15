#!/usr/bin/env python3
"""Honest Rust quality gate orchestrator with explicit TOOLCHAIN_MISSING reporting."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any


LANE_COMMANDS: dict[str, list[str]] = {
    "fmt": ["cargo", "fmt", "--all", "--check"],
    "clippy": ["cargo", "clippy", "--workspace", "--all-targets", "--all-features"],
    "test": ["cargo", "test", "--workspace", "--all-features"],
    "nextest": ["cargo", "nextest", "run", "--workspace", "--all-features"],
    "doc": ["cargo", "doc", "--workspace", "--no-deps", "--all-features"],
    "miri": ["cargo", "+nightly", "miri", "test"],
    "audit": ["cargo", "audit"],
    "deny": ["cargo", "deny", "check"],
    "coverage": ["cargo", "llvm-cov", "--workspace", "--all-features", "--summary-only"],
}


def resolve_root(target: Path) -> Path:
    target = target.resolve()
    if target.is_file() and target.name == "Cargo.toml":
        return target.parent
    if (target / "Cargo.toml").exists():
        return target
    for p in target.parents:
        if (p / "Cargo.toml").exists():
            return p
    return target


def run_lane(name: str, cargo_exe: str, root: Path, env: dict[str, str]) -> dict[str, Any]:
    cmd = list(LANE_COMMANDS[name])
    cmd[0] = cargo_exe
    t0 = time.monotonic()
    proc = subprocess.run(cmd, cwd=str(root), env=env, capture_output=True, text=True, check=False)
    elapsed_ms = int((time.monotonic() - t0) * 1000)

    # Fallback for clippy on older Cargo < 1.97 if CARGO_BUILD_WARNINGS isn't honored or explicit -D warnings desired
    if name == "clippy" and proc.returncode == 0 and "--" not in cmd:
        pass

    stdout_tail = "\n".join((proc.stdout or "").splitlines()[-25:])
    stderr_tail = "\n".join((proc.stderr or "").splitlines()[-25:])
    return {
        "lane": name,
        "command": " ".join(cmd),
        "exit_code": proc.returncode,
        "status": "PASS" if proc.returncode == 0 else "FAIL",
        "duration_ms": elapsed_ms,
        "stdout_tail": stdout_tail,
        "stderr_tail": stderr_tail,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Rust verification gates with honest evidence")
    parser.add_argument("path", help="Crate/workspace directory or Cargo.toml path")
    parser.add_argument("--format", choices=["json", "markdown"], default="markdown")
    parser.add_argument("--lanes", default="fmt,clippy,test,doc", help="Comma-separated lanes")
    parser.add_argument("--miri", action="store_true")
    parser.add_argument("--audit", action="store_true")
    parser.add_argument("--deny", action="store_true")
    parser.add_argument("--coverage", action="store_true")
    parser.add_argument("--allow-missing-toolchain", action="store_true")
    args = parser.parse_args()

    target = Path(args.path)
    if not target.exists():
        print(json.dumps({"status": "ERROR", "message": f"Path not found: {args.path}"}))
        return 1

    root = resolve_root(target)
    lanes = [x.strip() for x in args.lanes.split(",") if x.strip()]
    for extra, flag in [("miri", args.miri), ("audit", args.audit), ("deny", args.deny), ("coverage", args.coverage)]:
        if flag and extra not in lanes:
            lanes.append(extra)

    invalid = [x for x in lanes if x not in LANE_COMMANDS]
    if invalid:
        print(json.dumps({"status": "ERROR", "message": f"Unknown lanes: {invalid}"}))
        return 1

    cargo_exe = shutil.which("cargo")
    rustc_exe = shutil.which("rustc")
    if not cargo_exe or not rustc_exe:
        payload = {
            "status": "TOOLCHAIN_MISSING",
            "root": str(root),
            "cargo": cargo_exe or "TOOLCHAIN_MISSING",
            "rustc": rustc_exe or "TOOLCHAIN_MISSING",
            "requested_lanes": lanes,
            "lanes": [],
            "honesty_notice": (
                "Cargo/rustc are NOT installed in PATH. You MUST NOT claim compilation, "
                "clippy, fmt, or tests passed; report TOOLCHAIN_MISSING and exact unexecuted commands."
            ),
        }
        if args.format == "json":
            print(json.dumps(payload, indent=2))
        else:
            print(
                f"# Rust Quality Gate: TOOLCHAIN_MISSING\n\n"
                f"- **Root:** `{root}`\n"
                f"- **Notice:** {payload['honesty_notice']}\n"
                f"- **Requested lanes (unexecuted):** {', '.join(lanes)}\n"
            )
        return 0 if args.allow_missing_toolchain else 2

    env = os.environ.copy()
    # Rust 1.97+ native warning denial without invalidating RUSTFLAGS cache
    env.setdefault("CARGO_BUILD_WARNINGS", "deny")
    env.setdefault("RUSTDOCFLAGS", "-D warnings")

    results = [run_lane(lane, cargo_exe, root, env) for lane in lanes]
    overall = "PASS" if all(r["exit_code"] == 0 for r in results) else "FAIL"
    payload = {
        "status": overall,
        "root": str(root),
        "cargo": cargo_exe,
        "rustc": rustc_exe,
        "env_overrides": {"CARGO_BUILD_WARNINGS": env["CARGO_BUILD_WARNINGS"], "RUSTDOCFLAGS": env["RUSTDOCFLAGS"]},
        "lanes": results,
    }

    if args.format == "json":
        print(json.dumps(payload, indent=2))
    else:
        lines = [
            f"# Rust Quality Gate: {overall}",
            "",
            f"- **Root:** `{root}`",
            f"- **CARGO_BUILD_WARNINGS:** `{env['CARGO_BUILD_WARNINGS']}`",
            "",
            "| Lane | Status | Exit | Duration (ms) | Command |",
            "| --- | --- | --- | --- | --- |",
        ]
        for r in results:
            lines.append(f"| `{r['lane']}` | `{r['status']}` | {r['exit_code']} | {r['duration_ms']} | `{r['command']}` |")
        print("\n".join(lines))

    return 0 if overall == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
