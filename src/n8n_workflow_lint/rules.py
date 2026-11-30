"""The checks. Each takes a parsed workflow and returns Issues."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterator

from . import secrets

LEVELS = {"error": 0, "warning": 1, "info": 2}
LEGACY_HINTS = {
    "n8n-nodes-base.start": "n8n-nodes-base.manualTrigger",
    "n8n-nodes-base.cron": "n8n-nodes-base.scheduleTrigger",
    "n8n-nodes-base.interval": "n8n-nodes-base.scheduleTrigger",
    "n8n-nodes-base.function": "n8n-nodes-base.code",
    "n8n-nodes-base.functionItem": "n8n-nodes-base.code",
}
STICKY = "n8n-nodes-base.stickyNote"


@dataclass(frozen=True)
class Issue:
    level: str
    code: str
    message: str
    node: str | None = None


@dataclass
class Workflow:
    name: str
    nodes: list[dict]
    connections: dict
    settings: dict
    pin_data: dict
    raw: dict = field(repr=False, default_factory=dict)


def lookup(node_type: str) -> dict | None:
    """Node info by type; "<name>Tool" resolves to the tool variant of a node that can be used as an AI tool."""
    nodes = node_data()["nodes"]
    if node_type in nodes:
        return nodes[node_type]
    if node_type.endswith("Tool"):
        base = nodes.get(node_type[:-4])
        if base and base.get("tool"):
            out = {"versions": base["versions"], "hidden": False}
            if base.get("creds"):
                out["creds"] = base["creds"]
            return out
    return None


@lru_cache(maxsize=1)
def node_data() -> dict:
    return json.loads((Path(__file__).parent / "data" / "nodes.json").read_text(encoding="utf-8"))


def as_workflows(obj: Any, label: str) -> list[Workflow]:
    """Accept a workflow, {"workflow": {...}} (n8n.io template API), or a list of workflows."""
    items = obj if isinstance(obj, list) else [obj]
    out = []
    for i, item in enumerate(items):
        if isinstance(item, dict) and isinstance(item.get("workflow"), dict) and "nodes" not in item:
            item = item["workflow"]
        if not (isinstance(item, dict) and isinstance(item.get("nodes"), list)):
            continue
        name = item.get("name") if isinstance(item.get("name"), str) and item.get("name") else label
        if len(items) > 1:
            name = f"{name} [{i}]"
        out.append(Workflow(name, [n for n in item["nodes"] if isinstance(n, dict)],
                            item.get("connections") if isinstance(item.get("connections"), dict) else {},
                            item.get("settings") if isinstance(item.get("settings"), dict) else {},
                            item.get("pinData") if isinstance(item.get("pinData"), dict) else {}, item))
    return out


def strings(value: Any, path: str = "") -> Iterator[tuple[str, str]]:
    if isinstance(value, str):
        yield path, value
    elif isinstance(value, dict):
        for k, v in value.items():
            yield from strings(v, f"{path}.{k}" if path else str(k))
    elif isinstance(value, list):
        for i, v in enumerate(value):
            yield from strings(v, f"{path}[{i}]")


def _is_trigger(node: dict) -> bool:
    t = node.get("type", "")
    info = lookup(t)
    if info is not None:
        return bool(info.get("trigger"))
    return t.endswith("Trigger") or t.endswith(".webhook")


def _targets(connections: dict) -> Iterator[tuple[str, str, str]]:
    """(source name, connection type, target name) for every edge."""
    for source, kinds in connections.items():
        if not isinstance(kinds, dict):
            continue
        for kind, outputs in kinds.items():
            for out in outputs if isinstance(outputs, list) else []:
                for edge in out if isinstance(out, list) else []:
                    if isinstance(edge, dict) and isinstance(edge.get("node"), str):
                        yield source, kind, edge["node"]


# "$('Name')" must be followed by a node-data accessor; otherwise it is a cheerio/jQuery selector in a Code node.
_NODE_REF = [
    re.compile(r"""\$\(\s*(['"`])((?:(?!\1).)+)\1\s*\)\s*\.\s*(?:first|last|all|item|itemMatching|params|isExecuted|context)\b"""),
    re.compile(r"""\$node\[\s*(['"`])((?:(?!\1).)+)\1\s*\]"""),
    re.compile(r"""\$items\(\s*(['"`])((?:(?!\1).)+)\1"""),
]
_NODE_DOT = re.compile(r"\$node\.([A-Za-z_][A-Za-z0-9_]*)\b")


def check(wf: Workflow, template: bool = False) -> list[Issue]:
    """template=True: the workflow is meant for sharing, where credentials are removed on purpose,
    so missing-credential is reported as info instead of a warning."""
    issues: list[Issue] = []
    add = lambda level, code, msg, node=None: issues.append(Issue(level, code, msg, node))
    names = [n.get("name") for n in wf.nodes if isinstance(n.get("name"), str)]
    known = set(names)

    # --- structure
    seen: set[str] = set()
    for n in names:
        if n in seen and not any(i.code == "duplicate-node-name" and i.node == n for i in issues):
            add("error", "duplicate-node-name", f"two nodes are named '{n}'; n8n needs unique names", n)
        seen.add(n)
    for source, kind, target in _targets(wf.connections):
        if source not in known:
            add("error", "connection-unknown-node", f"connections start at '{source}', which is not a node in this workflow", source)
        if target not in known:
            add("error", "connection-unknown-node", f"'{source}' connects to '{target}', which is not a node in this workflow", source)
    for source in wf.connections:
        if source not in known and not any(i.code == "connection-unknown-node" and i.node == source for i in issues):
            add("error", "connection-unknown-node", f"connections start at '{source}', which is not a node in this workflow", source)

    # --- triggers and reachability
    if wf.nodes and not any(_is_trigger(n) for n in wf.nodes):
        add("warning", "no-trigger", "no trigger node, so the workflow cannot be activated (it can only be run by hand or from another workflow)")
    incoming = {t for _, _, t in _targets(wf.connections)}
    ai_children = {s for s, kind, _ in _targets(wf.connections) if kind != "main"}
    for n in wf.nodes:
        name = n.get("name")
        if not isinstance(name, str) or n.get("type") == STICKY or _is_trigger(n) or n.get("disabled"):
            continue
        if name not in incoming and name not in ai_children:
            add("warning", "unreachable-node", f"'{name}' has no incoming connection, so it never runs", name)

    # --- node types
    data = node_data()
    for n in wf.nodes:
        t, name = n.get("type"), n.get("name") if isinstance(n.get("name"), str) else None
        if not isinstance(t, str):
            add("error", "node-without-type", "a node has no 'type'", name)
            continue
        info = lookup(t)
        core = t.startswith("n8n-nodes-base.") or t.startswith("@n8n/n8n-nodes-langchain.")
        if info is None and core:
            hint = LEGACY_HINTS.get(t)
            msg = f"'{t}' is not a node type in n8n {data['n8n_version']}"
            add("warning", "unknown-core-node", msg + (f"; it was replaced by '{hint}'" if hint else "; check for a typo or a removed node"), name)
        elif info is not None:
            ver = n.get("typeVersion")
            if isinstance(ver, (int, float)) and ver not in info["versions"]:
                add("warning", "unknown-node-version", f"'{t}' has no version {ver} in n8n {data['n8n_version']} (known: {', '.join(map(str, info['versions']))})", name)
            replaced = info.get("replaced_by") or LEGACY_HINTS.get(t)
            if info.get("deprecated") or replaced:
                add("warning", "deprecated-node", f"'{t}' is deprecated" + (f"; use '{replaced}'" if replaced else ""), name)
            elif info.get("hidden"):
                add("info", "legacy-node", f"'{t}' is hidden from the node panel in n8n {data['n8n_version']} (kept for old workflows)", name)

    # --- credentials the node needs but does not have
    for n in wf.nodes:
        name = n.get("name") if isinstance(n.get("name"), str) else None
        if n.get("disabled") or not isinstance(n.get("type"), str):
            continue
        for cred in missing_credentials(n):
            add("info" if template else "warning", "missing-credential",
                f"needs a '{cred}' credential, but none is set on the node", name)

    # --- expressions that point at missing nodes
    for n in wf.nodes:
        name = n.get("name") if isinstance(n.get("name"), str) else None
        if n.get("type") == STICKY:
            continue
        reported: set[str] = set()
        for path, text in strings(n.get("parameters", {})):
            refs = [m.group(2) for rx in _NODE_REF for m in rx.finditer(text)] + [m.group(1) for m in _NODE_DOT.finditer(text)]
            for ref in refs:
                if ref not in known and ref not in reported:
                    reported.add(ref)
                    add("error", "expression-unknown-node", f"{path} refers to node '{ref}', which does not exist (renamed or deleted?)", name)

    # --- secrets, webhooks, URLs
    for n in wf.nodes:
        name = n.get("name") if isinstance(n.get("name"), str) else None
        found: set[tuple[str, str]] = set()
        _scan_params(n.get("parameters", {}), "", found, set())
        for label, shown in sorted(found):
            add("error", "hardcoded-secret", f"{label} in the node parameters ({shown}); move it to a credential", name)
        t = n.get("type", "")
        params = n.get("parameters", {}) if isinstance(n.get("parameters"), dict) else {}
        if t == "n8n-nodes-base.webhook" and params.get("authentication", "none") == "none":
            add("warning", "webhook-no-auth", "webhook accepts anyone who knows the URL (authentication is none)", name)
        if t == "n8n-nodes-base.httpRequest":
            url = params.get("url")
            if isinstance(url, str) and re.match(r"=?\s*http://(?!localhost|127\.|0\.0\.0\.0|host\.docker\.internal|\[::1\])", url):
                add("warning", "insecure-url", f"plain http URL: {url.lstrip('= ')[:80]}", name)

    # --- pinned data, error handling
    if wf.pin_data:
        leaks = _pin_data_leaks(wf.pin_data)
        total = sum(len(v) if isinstance(v, list) else 1 for v in wf.pin_data.values())
        if leaks:
            add("warning", "pindata-sensitive", f"pinned test data ({total} item(s)) contains {', '.join(sorted(leaks))}; remove it before sharing")
        else:
            add("info", "pindata-present", f"pinned test data ({total} item(s) on {len(wf.pin_data)} node(s)) is part of the file; remove it if it is real data")
    has_error_trigger = any(n.get("type") == "n8n-nodes-base.errorTrigger" for n in wf.nodes)
    handles = any(n.get("onError") in ("continueRegularOutput", "continueErrorOutput") or n.get("continueOnFail") for n in wf.nodes)
    external = [n for n in wf.nodes if n.get("type") == "n8n-nodes-base.httpRequest" or n.get("credentials")]
    if external and not wf.settings.get("errorWorkflow") and not has_error_trigger and not handles:
        add("info", "no-error-handling", f"{len(external)} node(s) call outside services, but no error workflow or per-node error handling is set")
    issues = apply_node_ignores(wf, issues)
    return sorted(issues, key=lambda i: (LEVELS[i.level], i.code, i.node or ""))


def required_credentials(node: dict) -> list[str]:
    """Credential types n8n requires for this node with its current parameters (conservative: only
    unconditional requirements and simple `parameter is one of [...]` conditions are evaluated)."""
    info = lookup(node.get("type", ""))
    ver = node.get("typeVersion")
    if not info or not info.get("creds") or not isinstance(ver, (int, float)):
        return []
    params = node.get("parameters") if isinstance(node.get("parameters"), dict) else {}
    for group in info["creds"]:
        if ver not in group["versions"]:
            continue
        needed = []
        for slot in group["required"]:
            if len(slot) == 1:
                needed.append(slot[0])
                continue
            cred, param, values = slot[0], slot[1], slot[2]
            if param in params:
                value = params[param]
            elif len(slot) > 3:
                value = slot[3]  # n8n leaves default values out of the export
            else:
                continue
            if isinstance(value, str) and value.startswith("="):
                continue  # set by an expression: unknown until run time
            if value in values:
                needed.append(cred)
        return needed
    return []


def missing_credentials(node: dict) -> list[str]:
    """Required credential types when the node has no credential at all. A node that has some other
    credential is left alone: the authentication setting may differ from what the export shows."""
    have = node.get("credentials")
    if isinstance(have, dict) and have:
        return []
    return required_credentials(node)


_IGNORE = re.compile(r"n8n-lint-ignore\b[ \t]*(?::[ \t]*([A-Za-z0-9_, \t-]*))?", re.I)


def node_ignores(node: dict) -> set[str] | None:
    """Rule codes ignored for this node by a line in its Notes, e.g. `n8n-lint-ignore: webhook-no-auth`.
    A bare `n8n-lint-ignore` ignores every rule for the node ("*"). None if there is no such line."""
    notes = node.get("notes")
    if not isinstance(notes, str):
        return None
    codes: set[str] | None = None
    for m in _IGNORE.finditer(notes):
        codes = codes or set()
        listed = {c.strip().lower() for c in (m.group(1) or "").split(",") if c.strip()}
        codes |= listed or {"*"}
    return codes


def apply_node_ignores(wf: Workflow, issues: list[Issue]) -> list[Issue]:
    """Drop issues a node's Notes ask to ignore; report ignore entries that matched nothing (info)."""
    rules: dict[str, set[str]] = {}
    for n in wf.nodes:
        codes = node_ignores(n)
        if codes is not None and isinstance(n.get("name"), str):
            rules[n["name"]] = codes
    if not rules:
        return issues
    used: dict[str, set[str]] = {name: set() for name in rules}
    kept = []
    for i in issues:
        codes = rules.get(i.node or "")
        if codes is not None and ("*" in codes or i.code in codes):
            used[i.node].add("*" if "*" in codes else i.code)
            continue
        kept.append(i)
    for name, codes in rules.items():
        for code in sorted(codes - used[name]):
            what = "a bare n8n-lint-ignore" if code == "*" else f"n8n-lint-ignore '{code}'"
            kept.append(Issue("info", "unused-ignore", f"{what} in the node notes matched no finding; remove it or fix the rule code", name))
    return kept


def _scan_params(value: Any, path: str, found: set[tuple[str, str]], handled: set[str]) -> None:
    if isinstance(value, dict):
        # n8n stores headers and query values as {"name": ..., "value": ...}
        n, v = value.get("name"), value.get("value")
        if isinstance(n, str) and isinstance(v, str) and secrets.SECRET_NAME.search(n):
            lit = v.strip()
            if secrets.plausible_secret(lit):
                found.add((f"secret in field '{n}'", secrets.mask_value(lit)))
                handled.add(v)
        for k, item in value.items():
            if isinstance(item, str) and k.lower() in secrets.DIRECT_NAMES:
                lit = item.strip()
                if secrets.plausible_secret(lit):
                    found.add((f"secret in field '{k}'", secrets.mask_value(lit)))
                    handled.add(item)
            _scan_params(item, f"{path}.{k}", found, handled)
    elif isinstance(value, list):
        for i, item in enumerate(value):
            _scan_params(item, f"{path}[{i}]", found, handled)
    elif isinstance(value, str) and value not in handled:
        for label, shown in secrets.find_in_text(value):
            found.add((label, shown))


_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


def _pin_data_leaks(pin: dict) -> set[str]:
    leaks: set[str] = set()
    for _, text in strings(pin):
        if any(not m.group(0).lower().endswith(("@example.com", "@example.org", "@example.net")) for m in _EMAIL.finditer(text)):
            leaks.add("email addresses")
        if secrets.find_in_text(text):
            leaks.add("token-like secrets")
    return leaks
