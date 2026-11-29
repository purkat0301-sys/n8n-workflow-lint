#!/usr/bin/env python3
"""Robustness eval on a folder of real-world n8n workflows you provide (the corpus is never stored here).

usage: run_eval.py <folder with workflow .json files> [--sample N] [--seed S]

1. Scan: count findings per rule on the unmodified files.
2. Mutations: take workflows that have no error-level finding and break each in one mechanical way.
   The expected rule is known by construction (no hand labels). Recall = mutated files where it fired.
3. Controls: add look-alike but harmless values; any hardcoded-secret / expression error is a false alarm.
Only aggregate numbers are printed.
"""

import argparse
import copy
import json
import random
import string
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from n8n_workflow_lint.rules import _targets, as_workflows, check  # noqa: E402


def rand(n, rng):
    return "".join(rng.choice(string.ascii_letters + string.digits) for _ in range(n))


def errors(wf_dict, label="x"):
    return {i.code for w in as_workflows(wf_dict, label) for i in check(w) if i.level == "error"}


def mutate(kind, wf, rng):
    wf = copy.deepcopy(wf)
    nodes = [n for n in wf["nodes"] if isinstance(n, dict) and isinstance(n.get("name"), str) and n.get("type") != "n8n-nodes-base.stickyNote"]
    conns = wf["connections"]
    touched = {x for src, _, tgt in _targets(conns) for x in (src, tgt)}
    linked = [n for n in nodes if n["name"] in touched]
    if not linked:
        return None
    victim = rng.choice(linked)
    if kind == "rename":
        victim["name"] += " (renamed)"
    elif kind == "delete":
        wf["nodes"] = [n for n in wf["nodes"] if n is not victim]
    elif kind == "duplicate-name":
        others = [n for n in nodes if n is not victim]
        if not others:
            return None
        victim["name"] = rng.choice(others)["name"]
    elif kind == "missing-reference":
        victim.setdefault("parameters", {})["zzNote"] = "={{ $('Zz Missing Node ' + 'X').item.json.a }}".replace("' + 'X", "X")
    elif kind == "bearer-header":
        victim.setdefault("parameters", {})["headerParameters"] = {"parameters": [{"name": "Authorization", "value": "Bearer " + rand(32, rng)}]}
    elif kind == "github-token":
        victim.setdefault("parameters", {})["zzBody"] = "token=ghp_" + rand(36, rng)
    elif kind == "aws-key":
        victim.setdefault("parameters", {})["zzCode"] = "const id = 'AKIA" + "".join(rng.choice(string.ascii_uppercase + string.digits) for _ in range(16)) + "';"
    elif kind == "ctl-expression-header":
        victim.setdefault("parameters", {})["headerParameters"] = {"parameters": [{"name": "Authorization", "value": "={{ 'Bearer ' + $json.token }}"}]}
    elif kind == "ctl-placeholder":
        victim.setdefault("parameters", {})["headerParameters"] = {"parameters": [{"name": "x-api-key", "value": "<YOUR_API_KEY>"}]}
    elif kind == "ctl-reference-existing":
        victim.setdefault("parameters", {})["zzNote"] = "={{ $('" + rng.choice(nodes)["name"] + "').item.json.a }}"
    elif kind == "ctl-cheerio":
        victim.setdefault("parameters", {})["zzCode"] = "$('div.card').each(x); $('#main').text();"
    return wf


EXPECT = {"rename": "connection-unknown-node", "delete": "connection-unknown-node", "duplicate-name": "duplicate-node-name",
          "missing-reference": "expression-unknown-node", "bearer-header": "hardcoded-secret", "github-token": "hardcoded-secret",
          "aws-key": "hardcoded-secret"}
CONTROLS = ["ctl-expression-header", "ctl-placeholder", "ctl-reference-existing", "ctl-cheerio"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", type=Path)
    ap.add_argument("--sample", type=int, default=2000)
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args()
    rng = random.Random(a.seed)
    files = sorted(a.folder.rglob("*.json"))
    loaded = []
    for p in files:
        try:
            obj = json.loads(p.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            continue
        if isinstance(obj, dict) and isinstance(obj.get("nodes"), list) and isinstance(obj.get("connections"), dict):
            loaded.append(obj)
    print(f"workflows loaded: {len(loaded)}")
    findings = Counter()
    for wf in loaded:
        for w in as_workflows(wf, "x"):
            for i in check(w):
                findings[(i.level, i.code)] += 1
    print("findings on unmodified files:")
    for (lvl, code), n in sorted(findings.items()):
        print(f"  {lvl:7} {code:26} {n}")
    clean = [wf for wf in loaded if not errors(wf) and len(wf["nodes"]) >= 3]
    rng.shuffle(clean)
    pool = clean[: a.sample]
    print(f"error-free workflows with >= 3 nodes: {len(clean)}; sample used: {len(pool)} (seed {a.seed})")
    print("mutation recall (expected rule fired / mutated files):")
    for kind, code in EXPECT.items():
        done = hit = 0
        for wf in pool:
            m = mutate(kind, wf, rng)
            if m is None:
                continue
            done += 1
            hit += code in errors(m)
        print(f"  {kind:18} -> {code:26} {hit}/{done}")
    print("controls (harmless look-alikes; false alarms / files):")
    for kind in CONTROLS:
        done = bad = 0
        for wf in pool:
            m = mutate(kind, wf, rng)
            if m is None:
                continue
            done += 1
            bad += bool(errors(m))
        print(f"  {kind:24} {bad}/{done}")


if __name__ == "__main__":
    main()
