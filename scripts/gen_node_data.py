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
        # required credentials per version: [credential type, parameter, [values]] or [credential type] if always needed.
        # Only conditions of the form show: {one parameter: [plain values]} are kept; anything more complex is dropped,
        # so the lint rule stays conservative.
        slots = []
        for cred in node.get("credentials") or []:
            if not cred.get("required"):
                continue
            opts = cred.get("displayOptions")
            if not opts:
                slots.append([cred["name"]])
                continue
            show = opts.get("show") or {}
            if set(opts) == {"show"} and len(show) == 1:
                (param, values), = show.items()
                if not param.startswith("@") and isinstance(values, list) and values and all(isinstance(v, (str, bool, int)) for v in values):
                    # n8n leaves default values out of exported JSON, so keep the default when every top-level
                    # property with that name agrees on it (otherwise the rule only looks at explicit values)
                    defaults = {json.dumps(pr.get("default")) for pr in node.get("properties") or []
                                if pr.get("name") == param and "default" in pr}
                    slot = [cred["name"], param, values]
                    if len(defaults) == 1:
                        slot.append(json.loads(defaults.pop()))
                    slots.append(slot)
        if slots:
            creds = entry.setdefault("creds", [])
            for v in versions:
                creds.append([v, slots])
n8n_version = json.loads((root / "n8n" / "package.json").read_text())["version"] if (root / "n8n" / "package.json").exists() else "unknown"
for entry in out.values():  # group versions that need the same credentials
    if "creds" in entry:
        groups: dict[str, list] = {}
        for v, slots in entry["creds"]:
            groups.setdefault(json.dumps(slots, sort_keys=True), []).append(v)
        entry["creds"] = [{"versions": sorted(set(vs)), "required": json.loads(k)} for k, vs in sorted(groups.items())]
dest = Path(__file__).resolve().parents[1] / "src" / "n8n_workflow_lint" / "data" / "nodes.json"
dest.write_text(json.dumps({"n8n_version": n8n_version, "nodes": dict(sorted(out.items()))}, indent=0, separators=(",", ":")) + "\n", encoding="utf-8")
print(f"{len(out)} node types from n8n {n8n_version} -> {dest}")
