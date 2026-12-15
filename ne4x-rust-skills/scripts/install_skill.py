#!/usr/bin/env python3
"""Installer/syncer for ne4x-rust-skills across Antigravity, Codex, Claude Code, and .agents."""

from __future__ import annotations

import argparse
import re
import shutil
from pathlib import Path

SKILL_ROOT = Path(__file__).resolve().parent.parent
INCLUDE_DIRS = ("references", "scripts", "assets", "evals")
INCLUDE_FILES = ("SKILL.md", "README.md")
TEXT_EXTENSIONS = {".md", ".py", ".toml", ".yml", ".yaml", ".json", ".dockerfile"}


def resolve_destination(target: str, repo_root: Path, custom_dest: str | None) -> Path:
    if target == "custom":
        if not custom_dest:
            raise ValueError("--dest is required when --target=custom")
        return Path(custom_dest).resolve()
    mapping = {
        "agents-local": repo_root / ".agents" / "skills" / "ne4x-rust-skills",
        "agents-global": Path.home() / ".agents" / "skills" / "ne4x-rust-skills",
        "antigravity": Path.home() / ".gemini" / "antigravity" / "skills" / "ne4x-rust-skills",
        "codex": repo_root / ".codex" / "skills" / "ne4x-rust-skills",
        "claude": repo_root / ".claude" / "skills" / "ne4x-rust-skills",
    }
    return mapping[target].resolve()


def verify_source_skill(root: Path) -> list[str]:
    errors: list[str] = []
    skill_md = root / "SKILL.md"
    if not skill_md.exists():
        errors.append("Missing SKILL.md")
        return errors

    raw = skill_md.read_bytes()
    if len(raw) > 20_000:
        errors.append(f"SKILL.md exceeds 20,000 bytes ({len(raw)} bytes)")

    text = raw.decode("utf-8")
    for rel in re.findall(r"\]\(((?:references|scripts|assets|evals)/[^)#]+)\)", text):
        if not (root / rel).exists():
            errors.append(f"Broken relative link in SKILL.md: {rel}")

    for d in INCLUDE_DIRS:
        if not (root / d).is_dir():
            errors.append(f"Missing directory: {d}/")

    return errors


def copy_normalized(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if src.suffix.lower() in TEXT_EXTENSIONS or src.name.startswith("Dockerfile"):
        content = src.read_text(encoding="utf-8").replace("\r\n", "\n")
        dst.write_bytes(content.encode("utf-8"))
    else:
        shutil.copy2(src, dst)


def collect_files(root: Path) -> list[Path]:
    files: list[Path] = []
    for fname in INCLUDE_FILES:
        p = root / fname
        if p.exists():
            files.append(p)
    for dname in INCLUDE_DIRS:
        d = root / dname
        if d.exists():
            for item in sorted(d.rglob("*")):
                if item.is_file() and "__pycache__" not in item.parts:
                    files.append(item)
    return files


def main() -> int:
    parser = argparse.ArgumentParser(description="Install or verify ne4x-rust-skills")
    parser.add_argument(
        "--target",
        choices=["agents-local", "agents-global", "antigravity", "codex", "claude", "custom"],
        default="agents-local",
    )
    parser.add_argument("--dest", help="Destination path when --target=custom")
    parser.add_argument("--repo-root", default=str(SKILL_ROOT.parent))
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()

    if args.verify:
        errs = verify_source_skill(SKILL_ROOT)
        if errs:
            for e in errs:
                print(f"VERIFY ERROR: {e}")
            return 1
        print(f"Source verification OK: {SKILL_ROOT}")

    try:
        dest = resolve_destination(args.target, Path(args.repo_root).resolve(), args.dest)
    except ValueError as exc:
        print(f"ERROR: {exc}")
        return 1

    files = collect_files(SKILL_ROOT)
    if args.dry_run:
        print(f"[DRY-RUN] Would sync {len(files)} files from {SKILL_ROOT} -> {dest}")
        return 0

    if dest.exists():
        shutil.rmtree(dest)
    for src in files:
        rel = src.relative_to(SKILL_ROOT)
        copy_normalized(src, dest / rel)

    if args.verify:
        errs = verify_source_skill(dest)
        if errs:
            for e in errs:
                print(f"DEST VERIFY ERROR: {e}")
            return 1

    print(f"Installed {len(files)} files to {dest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
