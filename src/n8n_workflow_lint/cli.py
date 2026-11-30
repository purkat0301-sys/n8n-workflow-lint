"""Command line: n8n-workflow-lint FILE_OR_FOLDER ..."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from . import __version__
from .rules import LEVELS, Issue, as_workflows, check, node_data

COLORS = {"error": "31", "warning": "33", "info": "36"}


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="n8n-workflow-lint", description="Static checks for n8n workflow JSON files (offline).")
    p.add_argument("paths", nargs="+", type=Path, help="workflow .json files or folders (searched recursively)")
    p.add_argument("--strict", action="store_true", help="exit 1 on warnings too")
    p.add_argument("--level", choices=["error", "warning", "info"], default="warning", help="lowest level to show (default: warning)")
    p.add_argument("--ignore", default="", help="comma-separated rule codes to skip")
    p.add_argument("--template", action="store_true",
                   help="files are shareable templates (credentials removed on purpose): missing-credential becomes info")
    p.add_argument("--format", choices=["text", "json", "github"], default="text")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__} (node data from n8n {node_data()['n8n_version']})")
    return p


def _files(paths: list[Path]) -> tuple[list[Path], list[str]]:
    out, errors = [], []
    for path in paths:
        if path.is_file():
            out.append(path)
        elif path.is_dir():
            out.extend(sorted(p for p in path.rglob("*.json") if p.is_file()))
        else:
            errors.append(f"not found: {path}")
    return out, errors


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    files, errors = _files(args.paths)
    ignore = {c.strip() for c in args.ignore.split(",") if c.strip()}
    explicit = {p for p in args.paths if p.is_file()}
    results: list[tuple[str, str, list[Issue]]] = []  # (file, workflow name, issues)
    skipped = 0
    for f in files:
        try:
            obj = json.loads(f.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as exc:
            if f in explicit:
                errors.append(f"cannot read {f}: {exc}")
            else:
                skipped += 1
            continue
        wfs = as_workflows(obj, f.stem)
        if not wfs:
            if f in explicit:
                errors.append(f"{f} is not an n8n workflow (no 'nodes' list)")
            else:
                skipped += 1
            continue
        for wf in wfs:
            results.append((str(f), wf.name, [i for i in check(wf, args.template) if i.code not in ignore]))
    for e in errors:
        print(f"n8n-workflow-lint: {e}", file=sys.stderr)
    if errors and not results:
        return 2
    shown = LEVELS[args.level]
    counts = {"error": 0, "warning": 0, "info": 0}
    for _, _, issues in results:
        for i in issues:
            counts[i.level] += 1
    if args.format == "json":
        print(json.dumps({"workflows_checked": len(results), "skipped_files": skipped, **{k + "s": v for k, v in counts.items()},
                          "results": [{"file": f, "workflow": n, "issues": [i.__dict__ for i in iss if LEVELS[i.level] <= shown]} for f, n, iss in results]}, indent=2))
    elif args.format == "github":
        for f, _, iss in results:
            for i in iss:
                if LEVELS[i.level] <= shown:
                    cmd = {"error": "error", "warning": "warning", "info": "notice"}[i.level]
                    where = f" ({i.node})" if i.node else ""
                    print(f"::{cmd} file={f},title=n8n-workflow-lint {i.code}::{i.message}{where}".replace("\n", " "))
    else:
        color = bool(os.environ.get("FORCE_COLOR")) and not os.environ.get("NO_COLOR") or (sys.stdout.isatty() and not os.environ.get("NO_COLOR"))
        paint = (lambda lv, t: f"\x1b[{COLORS[lv]}m{t}\x1b[0m") if color else (lambda lv, t: t)
        for f, name, iss in results:
            vis = [i for i in iss if LEVELS[i.level] <= shown]
            if not vis:
                continue
            print(f"{f}" + (f"  ({name})" if name != Path(f).stem else ""))
            for i in vis:
                where = f"[{i.node}] " if i.node else ""
                print(f"  {paint(i.level, i.level.ljust(7))} {where}{i.message}  [{i.code}]")
        clean = sum(1 for _, _, iss in results if not [i for i in iss if LEVELS[i.level] <= LEVELS["warning"]])
        extra = f", {counts['info']} info" if counts["info"] and shown == 2 else ""
        print(f"{len(results)} workflow(s) checked" + (f", {skipped} non-workflow file(s) skipped" if skipped else "")
              + f": {clean} clean, {counts['error']} error(s), {counts['warning']} warning(s){extra}")
    if not results and not errors:
        print("n8n-workflow-lint: no workflow files found", file=sys.stderr)
        return 2
    return 1 if counts["error"] or (args.strict and counts["warning"]) else 0
