import json
from pathlib import Path

import pytest


def node(name, type_="n8n-nodes-base.set", params=None, version=None, **extra):
    n = {"name": name, "type": type_, "typeVersion": version or 1, "position": [0, 0], "parameters": params or {}}
    n.update(extra)
    return n


def link(*names):
    """A main-connection chain a -> b -> c."""
    conns = {}
    for a, b in zip(names, names[1:]):
        conns[a] = {"main": [[{"node": b, "type": "main", "index": 0}]]}
    return conns


def workflow(nodes, connections=None, **extra):
    wf = {"name": "t", "nodes": nodes, "connections": connections or {}, "settings": {}}
    wf.update(extra)
    return wf


def good():
    """A small, valid workflow that should produce no warnings or errors."""
    return workflow([
        node("Manual", "n8n-nodes-base.manualTrigger"),
        node("Fetch", "n8n-nodes-base.httpRequest", {"url": "https://api.example.com/items"}, version=4.2, credentials={"httpHeaderAuth": {"id": "1", "name": "x"}}),
        node("Shape", "n8n-nodes-base.set", {"value": "={{ $('Fetch').first().json.id }}"}, version=3.4),
    ], link("Manual", "Fetch", "Shape"), settings={"errorWorkflow": "abc"})


@pytest.fixture()
def write(tmp_path):
    def _write(name, obj):
        p = tmp_path / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(obj if isinstance(obj, str) else json.dumps(obj), encoding="utf-8")
        return p
    return _write
