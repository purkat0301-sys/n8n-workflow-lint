#!/usr/bin/env python3
"""Regenerate src/n8n_workflow_lint/data/nodes.json from an installed n8n.

usage: gen_node_data.py <node_modules dir that holds n8n-nodes-base and @n8n/n8n-nodes-langchain>

Only identifiers are kept (type name, versions, flags), not node code or descriptions.
"""

import json
import sys
from pathlib import Path

root = Path(sys.argv[1])
sources = [("n8n-nodes-base", root / "n8n-nodes-base" / "dist" / "types" / "nodes.json"),
           ("@n8n/n8n-nodes-langchain", root / "@n8n" / "n8n-nodes-langchain" / "dist" / "types" / "nodes.json")]
out: dict[str, dict] = {}
for prefix, path in sources:
    for node in json.loads(path.read_text(encoding="utf-8")):
        name = f"{prefix}.{node['name']}"
        versions = node["version"] if isinstance(node["version"], list) else [node["version"]]
        entry = out.setdefault(name, {"versions": [], "hidden": True})
        entry["versions"] = sorted(set(entry["versions"]) | set(versions))
        entry["hidden"] = entry["hidden"] and bool(node.get("hidden"))  # visible if any copy is visible
        if "trigger" in node.get("group", []):
            entry["trigger"] = True
        if node.get("usableAsTool"):
            entry["tool"] = True  # n8n also exposes "<name>Tool" as a node type
        if node.get("webhooks"):
            entry["webhook"] = True
        if node.get("replacedByNodeType"):
            entry["replaced_by"] = node["replacedByNodeType"]
        if node.get("deprecated"):
            entry["deprecated"] = True
n8n_version = json.loads((root / "n8n" / "package.json").read_text())["version"] if (root / "n8n" / "package.json").exists() else "unknown"
dest = Path(__file__).resolve().parents[1] / "src" / "n8n_workflow_lint" / "data" / "nodes.json"
dest.write_text(json.dumps({"n8n_version": n8n_version, "nodes": dict(sorted(out.items()))}, indent=0, separators=(",", ":")) + "\n", encoding="utf-8")
print(f"{len(out)} node types from n8n {n8n_version} -> {dest}")
