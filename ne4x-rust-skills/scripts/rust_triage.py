#!/usr/bin/env python3
"""Deterministic Cargo/Rust workspace triage and static hazard scanner."""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import tomllib
from pathlib import Path
from typing import Any


STACK_MAP = {
    "async_runtime": {"tokio", "async-std", "smol", "embassy-executor", "futures", "rtic"},
    "web_rpc": {"axum", "actix-web", "tonic", "warp", "rocket", "poem", "tower", "hyper", "reqwest"},
    "data": {"sqlx", "diesel", "sea-orm", "redis", "deadpool", "bb8", "serde", "serde_json"},
    "cli_tui": {"clap", "ratatui", "crossterm", "indicatif", "dialoguer"},
    "interop": {"pyo3", "numpy", "bindgen", "cbindgen", "windows", "windows-sys", "wasm-bindgen", "wit-bindgen", "cxx"},
    "testing": {"proptest", "rstest", "mockall", "criterion", "insta", "assert_cmd", "predicates", "loom", "wiremock"},
    "observability": {"tracing", "tracing-subscriber", "opentelemetry", "metrics"},
    "security": {"argon2", "pasetors", "jsonwebtoken", "zeroize", "subtle", "ring", "rustls"},
}

PLAYBOOK_ROUTES = {
    "01-language-core-and-types.md": "Always relevant for ownership, lifetimes, typestate, Edition 2024 & Rust 1.85-1.100 idioms",
    "02-api-design-and-cargo.md": "Cargo workspace setup, API Guidelines (C-*), lints, MSRV, resolver v3",
    "03-error-handling-and-resilience.md": "thiserror/anyhow boundaries, Result<T, !>, panic/DropGuard rollback",
    "04-concurrency-and-async-tokio.md": "Tokio/async/threads/atomics/Rayon/JoinSet/CancellationToken",
    "05-web-apis-data-and-observability.md": "Axum/Actix/Tonic/Reqwest/SQLx/Diesel/Serde/tracing",
    "06-cli-tui-and-system-tools.md": "clap/BufRead/ratatui/assert_cmd/insta",
    "07-unsafe-ffi-miri-and-os.md": "unsafe/FFI/Miri/Tree Borrows/bindgen/windows-rs/Box::into_non_null",
    "08-python-interop-pyo3.md": "PyO3/maturin/GIL release/ManyLinux wheels",
    "09-macros-and-metaprogramming.md": "macro_rules!/proc-macros/syn/quote",
    "10-testing-benchmarks-and-perf.md": "proptest/rstest/mockall/nextest/llvm-cov/criterion/SIMD/REA oracle",
    "11-wasm-and-no-std-embedded.md": "#![no_std]/heapless/embassy/wasm32/WASI/Rust 1.96 WASM linking",
    "12-security-supply-chain-and-deploy.md": "Argon2/Paseto/cargo-audit/cargo-deny/min-publish-age/musl/distroless",
}


def resolve_cargo_root(target: Path) -> Path:
    target = target.resolve()
    if target.is_file() and target.name == "Cargo.toml":
        return target.parent
    if (target / "Cargo.toml").exists():
        return target
    for parent in target.parents:
        if (parent / "Cargo.toml").exists():
            return parent
    return target


def read_toml(path: Path) -> dict[str, Any]:
    with path.open("rb") as f:
        return tomllib.load(f)


def probe_toolchain() -> dict[str, str]:
    tools = ["rustc", "cargo", "rustfmt", "cargo-nextest", "cargo-audit", "cargo-deny", "cargo-llvm-cov"]
    results: dict[str, str] = {}
    for tool in tools:
        exe = shutil.which(tool)
        if not exe:
            results[tool] = "TOOLCHAIN_MISSING"
            continue
        try:
            proc = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=5, check=False)
            out = (proc.stdout or proc.stderr).strip().splitlines()
            results[tool] = out[0] if proc.returncode == 0 and out else "TOOLCHAIN_MISSING"
        except Exception:
            results[tool] = "TOOLCHAIN_MISSING"

    cargo_exe = shutil.which("cargo")
    if cargo_exe:
        for sub in ("clippy", "miri"):
            try:
                proc = subprocess.run([cargo_exe, sub, "--version"], capture_output=True, text=True, timeout=5, check=False)
                out = (proc.stdout or proc.stderr).strip().splitlines()
                results[f"cargo-{sub}"] = out[0] if proc.returncode == 0 and out else "TOOLCHAIN_MISSING"
            except Exception:
                results[f"cargo-{sub}"] = "TOOLCHAIN_MISSING"
    else:
        results["cargo-clippy"] = "TOOLCHAIN_MISSING"
        results["cargo-miri"] = "TOOLCHAIN_MISSING"
    return results


def expand_members(root: Path, patterns: list[str]) -> list[Path]:
    found: list[Path] = []
    for pat in patterns:
        if any(ch in pat for ch in "*?["):
            for p in sorted(root.glob(pat)):
                if p.is_dir() and (p / "Cargo.toml").exists():
                    found.append(p)
        else:
            p = root / pat
            if (p / "Cargo.toml").exists():
                found.append(p)
    return found


def collect_deps(toml_data: dict[str, Any]) -> set[str]:
    deps: set[str] = set()
    for section in ("dependencies", "dev-dependencies", "build-dependencies"):
        tbl = toml_data.get(section)
        if isinstance(tbl, dict):
            deps.update(tbl.keys())
    target_tbl = toml_data.get("target")
    if isinstance(target_tbl, dict):
        for cfg_val in target_tbl.values():
            if isinstance(cfg_val, dict):
                for section in ("dependencies", "dev-dependencies", "build-dependencies"):
                    sub = cfg_val.get(section)
                    if isinstance(sub, dict):
                        deps.update(sub.keys())
    ws_deps = toml_data.get("workspace", {}).get("dependencies")
    if isinstance(ws_deps, dict):
        deps.update(ws_deps.keys())
    return deps


def count_braces_outside_literals(line: str) -> tuple[int, int]:
    """Approximate brace delta ignoring string literals and // line comments."""
    cleaned = re.sub(r"//.*", "", line)
    cleaned = re.sub(r'"(?:\\.|[^"\\])*"', '""', cleaned)
    return cleaned.count("{"), cleaned.count("}")


def scan_rust_file(path: Path, rel_path: str) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()
    hazards: list[dict[str, Any]] = []

    is_test_dir = any(part in ("tests", "benches", "examples") for part in Path(rel_path).parts[:-1])
    has_no_std = "#![no_std]" in text or "no_std)" in text
    has_proc_macro = "proc-macro" in text or "#[proc_macro" in text

    brace_depth = 0
    in_cfg_test = False
    cfg_test_pending = False
    cfg_test_entry_depth = 0

    in_async_fn = False
    async_pending = False
    async_entry_depth = 0

    re_unsafe = re.compile(r"\bunsafe\b(?:\s*\{|\s+(?:fn|impl|trait|extern)\b)")
    re_safety_comment = re.compile(r"(?://\s*SAFETY:|///\s*#\s*Safety)", re.IGNORECASE)
    re_unwrap = re.compile(r"\.(?:unwrap|expect)\s*\(")
    re_static_mut = re.compile(r"\bstatic\s+mut\b")
    re_bare_extern = re.compile(r'^(?!.*\bunsafe\b)\s*(?:pub\s+)?extern\s+"[^"]+"\s*\{')
    re_unsafe_attr = re.compile(r"#\[\s*(?:no_mangle|export_name\s*=|link_section\s*=)")
    re_env_mut = re.compile(r"\b(?:std::)?env::(?:set_var|remove_var)\s*\(")
    re_box_leak = re.compile(r"\bBox::leak\b")
    re_async_block_hazard = re.compile(r"\b(?:std::thread::sleep|std::sync::Mutex|std::fs::)\b")
    re_mutex_lock = re.compile(r"\.lock\s*\(\s*\)")

    # Quick file-level check for lock held across .await inside async fns
    async_fn_spans: list[tuple[int, int, str]] = []

    for idx, line in enumerate(lines, start=1):
        stripped = line.strip()
        opens, closes = count_braces_outside_literals(line)

        if not in_cfg_test and re.search(r"#\[\s*cfg\s*\(\s*test\s*\)\s*\]", stripped):
            cfg_test_pending = True
            cfg_test_entry_depth = brace_depth

        if not in_async_fn and re.search(r"\basync\s+(?:unsafe\s+)?fn\b", stripped):
            async_pending = True
            async_entry_depth = brace_depth

        if cfg_test_pending and opens > 0:
            in_cfg_test = True
            cfg_test_pending = False

        if async_pending and opens > 0:
            in_async_fn = True
            async_pending = False
            async_fn_spans.append((idx, idx, stripped))

        in_test_context = is_test_dir or in_cfg_test

        if not stripped.startswith("//"):
            if re_unsafe.search(line) and "unsafe extern" not in line:
                window = "\n".join(lines[max(0, idx - 6) : idx - 1])
                if not re_safety_comment.search(window):
                    hazards.append(
                        {
                            "kind": "unsafe_without_safety_comment",
                            "severity": "high",
                            "file": rel_path,
                            "line": idx,
                            "snippet": stripped[:120],
                        }
                    )

            if not in_test_context and re_unwrap.search(line):
                hazards.append(
                    {
                        "kind": "unwrap_expect_in_prod",
                        "severity": "medium",
                        "file": rel_path,
                        "line": idx,
                        "snippet": stripped[:120],
                    }
                )

            if re_static_mut.search(line):
                hazards.append(
                    {
                        "kind": "edition_2024_static_mut",
                        "severity": "critical",
                        "file": rel_path,
                        "line": idx,
                        "snippet": stripped[:120],
                    }
                )

            if re_bare_extern.search(line):
                hazards.append(
                    {
                        "kind": "edition_2024_bare_extern",
                        "severity": "high",
                        "file": rel_path,
                        "line": idx,
                        "snippet": stripped[:120],
                    }
                )

            if re_unsafe_attr.search(line):
                hazards.append(
                    {
                        "kind": "edition_2024_unsafe_attr",
                        "severity": "high",
                        "file": rel_path,
                        "line": idx,
                        "snippet": stripped[:120],
                    }
                )

            if re_env_mut.search(line):
                hazards.append(
                    {
                        "kind": "edition_2024_env_mutation",
                        "severity": "critical",
                        "file": rel_path,
                        "line": idx,
                        "snippet": stripped[:120],
                    }
                )

            if re_box_leak.search(line):
                hazards.append(
                    {
                        "kind": "box_leak_roundtrip",
                        "severity": "high",
                        "file": rel_path,
                        "line": idx,
                        "snippet": stripped[:120],
                    }
                )

            if in_async_fn and not in_test_context:
                if re_async_block_hazard.search(line) or (re_mutex_lock.search(line) and "tokio::sync" not in text):
                    hazards.append(
                        {
                            "kind": "async_blocking_hazards",
                            "severity": "critical",
                            "file": rel_path,
                            "line": idx,
                            "snippet": stripped[:120],
                        }
                    )

        brace_depth = max(0, brace_depth + opens - closes)
        if in_cfg_test and brace_depth <= cfg_test_entry_depth:
            in_cfg_test = False
        if in_async_fn and brace_depth <= async_entry_depth:
            in_async_fn = False

    return {
        "hazards": hazards,
        "has_no_std": has_no_std,
        "has_proc_macro": has_proc_macro,
    }


def recommend_playbooks(stack: dict[str, list[str]], hazards: list[dict[str, Any]], has_no_std: bool, has_proc_macro: bool) -> list[str]:
    recs = ["references/01-language-core-and-types.md", "references/02-api-design-and-cargo.md"]
    kinds = {h["kind"] for h in hazards}

    if stack["async_runtime"] or "async_blocking_hazards" in kinds:
        recs.append("references/04-concurrency-and-async-tokio.md")
    if stack["web_rpc"] or stack["data"] or stack["observability"]:
        recs.append("references/05-web-apis-data-and-observability.md")
    if stack["cli_tui"]:
        recs.append("references/06-cli-tui-and-system-tools.md")
    if (
        kinds & {"unsafe_without_safety_comment", "edition_2024_static_mut", "edition_2024_bare_extern", "edition_2024_unsafe_attr", "edition_2024_env_mutation", "box_leak_roundtrip"}
        or any(c in stack["interop"] for c in ("bindgen", "cbindgen", "windows", "windows-sys", "cxx"))
    ):
        recs.append("references/07-unsafe-ffi-miri-and-os.md")
    if any(c in stack["interop"] for c in ("pyo3", "numpy")):
        recs.append("references/08-python-interop-pyo3.md")
    if has_proc_macro:
        recs.append("references/09-macros-and-metaprogramming.md")
    if stack["testing"]:
        recs.append("references/10-testing-benchmarks-and-perf.md")
    if has_no_std or any(c in stack["interop"] for c in ("wasm-bindgen", "wit-bindgen")):
        recs.append("references/11-wasm-and-no-std-embedded.md")
    if stack["security"] or "unwrap_expect_in_prod" in kinds:
        recs.append("references/03-error-handling-and-resilience.md")
    if stack["security"]:
        recs.append("references/12-security-supply-chain-and-deploy.md")

    seen: set[str] = set()
    ordered: list[str] = []
    for r in recs:
        if r not in seen:
            seen.add(r)
            ordered.append(r)
    return ordered


def triage_workspace(target: Path, max_findings: int = 50) -> dict[str, Any]:
    root = resolve_cargo_root(target)
    root_toml_path = root / "Cargo.toml"
    packages: list[dict[str, Any]] = []
    all_deps: set[str] = set()
    topology = "no-cargo-manifest"
    resolver = None
    has_ws_lints = False
    has_cargo_lints = False

    if root_toml_path.exists():
        root_toml = read_toml(root_toml_path)
        all_deps.update(collect_deps(root_toml))
        ws = root_toml.get("workspace")
        ws_pkg = ws.get("package", {}) if isinstance(ws, dict) else {}
        if isinstance(ws, dict):
            topology = "workspace" if "package" not in root_toml else "workspace-with-root-package"
            resolver = ws.get("resolver")
            ws_lints = ws.get("lints", {})
            has_ws_lints = bool(ws_lints)
            has_cargo_lints = isinstance(ws_lints, dict) and "cargo" in ws_lints
            if "package" in root_toml:
                pkg = root_toml["package"]
                packages.append(
                    {
                        "name": pkg.get("name", root.name),
                        "edition": pkg.get("edition", ws_pkg.get("edition", "2015")),
                        "rust_version": pkg.get("rust-version", ws_pkg.get("rust-version")),
                        "path": ".",
                    }
                )
            for member_dir in expand_members(root, ws.get("members", [])):
                m_toml = read_toml(member_dir / "Cargo.toml")
                all_deps.update(collect_deps(m_toml))
                pkg = m_toml.get("package", {})
                ed = pkg.get("edition")
                if isinstance(ed, dict) and ed.get("workspace"):
                    ed = ws_pkg.get("edition", "unknown")
                rv = pkg.get("rust-version")
                if isinstance(rv, dict) and rv.get("workspace"):
                    rv = ws_pkg.get("rust-version")
                packages.append(
                    {
                        "name": pkg.get("name", member_dir.name),
                        "edition": ed or "2015",
                        "rust_version": rv,
                        "path": str(member_dir.relative_to(root)).replace("\\", "/"),
                    }
                )
        elif "package" in root_toml:
            topology = "single-crate"
            pkg = root_toml["package"]
            resolver = pkg.get("resolver")
            lints = root_toml.get("lints", {})
            has_ws_lints = bool(lints)
            has_cargo_lints = isinstance(lints, dict) and "cargo" in lints
            packages.append(
                {
                    "name": pkg.get("name", root.name),
                    "edition": pkg.get("edition", "2015"),
                    "rust_version": pkg.get("rust-version"),
                    "path": ".",
                }
            )

    detected_stack: dict[str, list[str]] = {}
    for category, names in STACK_MAP.items():
        detected_stack[category] = sorted(all_deps & names)

    hazards: list[dict[str, Any]] = []
    has_no_std = False
    has_proc_macro = False
    rs_files_scanned = 0

    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in {"target", ".git", "node_modules"}]
        for fn in sorted(filenames):
            if not fn.endswith(".rs"):
                continue
            fpath = Path(dirpath) / fn
            rel = str(fpath.relative_to(root)).replace("\\", "/")
            rs_files_scanned += 1
            res = scan_rust_file(fpath, rel)
            hazards.extend(res["hazards"])
            has_no_std = has_no_std or res["has_no_std"]
            has_proc_macro = has_proc_macro or res["has_proc_macro"]

    toolchain = probe_toolchain()
    recs = recommend_playbooks(detected_stack, hazards, has_no_std, has_proc_macro)

    return {
        "root": str(root),
        "topology": topology,
        "resolver": resolver,
        "has_lints": has_ws_lints,
        "has_cargo_lints": has_cargo_lints,
        "has_no_std": has_no_std,
        "packages": packages,
        "detected_stack": detected_stack,
        "rs_files_scanned": rs_files_scanned,
        "total_hazards": len(hazards),
        "hazards": hazards[:max_findings],
        "toolchain": toolchain,
        "recommended_playbooks": recs,
    }


def format_markdown(report: dict[str, Any]) -> str:
    lines = [
        "# Rust Workspace Triage",
        "",
        f"- **Root:** `{report['root']}`",
        f"- **Topology:** `{report['topology']}` (resolver: `{report['resolver']}`, lints: `{report['has_lints']}`, cargo_lints: `{report['has_cargo_lints']}`, no_std: `{report['has_no_std']}`)",
        f"- **Files scanned:** {report['rs_files_scanned']} `.rs` files | **Hazards found:** {report['total_hazards']}",
        "",
        "## Packages",
        "| Name | Edition | MSRV | Path |",
        "| --- | --- | --- | --- |",
    ]
    for p in report["packages"]:
        lines.append(f"| `{p['name']}` | `{p['edition']}` | `{p['rust_version'] or 'unset'}` | `{p['path']}` |")

    lines.extend(["", "## Detected Stack"])
    for k, v in report["detected_stack"].items():
        if v:
            lines.append(f"- **{k}:** {', '.join(f'`{x}`' for x in v)}")

    lines.extend(["", "## Hazards (Production-Scoped)", "| Severity | Kind | Location | Snippet |", "| --- | --- | --- | --- |"])
    for h in report["hazards"]:
        snip = h["snippet"].replace("|", "\\|")
        lines.append(f"| `{h['severity']}` | `{h['kind']}` | `{h['file']}:{h['line']}` | `{snip}` |")

    lines.extend(["", "## Toolchain Probe"])
    for k, v in report["toolchain"].items():
        lines.append(f"- `{k}`: `{v}`")

    lines.extend(["", "## Recommended Playbooks"])
    for r in report["recommended_playbooks"]:
        desc = PLAYBOOK_ROUTES.get(Path(r).name, "")
        lines.append(f"- `{r}` — {desc}")

    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Deterministic Cargo/Rust workspace triage")
    parser.add_argument("path", help="Crate/workspace directory or Cargo.toml path")
    parser.add_argument("--format", choices=["json", "markdown"], default="markdown")
    parser.add_argument("--max-findings", type=int, default=50)
    args = parser.parse_args()

    target = Path(args.path)
    if not target.exists():
        print(json.dumps({"error": f"Path not found: {args.path}"}))
        return 1

    report = triage_workspace(target, max_findings=args.max_findings)
    if args.format == "json":
        print(json.dumps(report, indent=2))
    else:
        print(format_markdown(report), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
