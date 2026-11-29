import copy

import pytest
from conftest import good, link, node, workflow

from n8n_workflow_lint import secrets
from n8n_workflow_lint.rules import as_workflows, check


def run(obj, level=None):
    wf = as_workflows(obj, "t")[0]
    return [i for i in check(wf) if level in (None, i.level)]


def codes(obj, level=None):
    return sorted({i.code for i in run(obj, level)})


def test_good_workflow_is_clean():
    assert run(good()) == []


def test_duplicate_node_names_reported_once():
    wf = good()
    wf["nodes"] += [node("Shape"), node("Shape")]
    assert [i.code for i in run(wf) if i.code == "duplicate-node-name"] == ["duplicate-node-name"]


def test_connection_to_or_from_unknown_node():
    wf = good()
    wf["connections"]["Shape"] = {"main": [[{"node": "Gone", "type": "main", "index": 0}]]}
    wf["connections"]["Ghost"] = {"main": [[{"node": "Shape", "type": "main", "index": 0}]]}
    msgs = [i.message for i in run(wf) if i.code == "connection-unknown-node"]
    assert any("'Gone'" in m for m in msgs) and any("'Ghost'" in m for m in msgs)


@pytest.mark.parametrize("expr", [
    "={{ $('Old Name').item.json.x }}", "={{ $node[\"Old Name\"].json.x }}", "={{ $node['Old Name'].json.x }}",
    "={{ $items(\"Old Name\") }}", "={{ $node.OldName.json.x }}",
])
def test_expressions_pointing_at_missing_nodes(expr):
    wf = good()
    wf["nodes"][2]["parameters"] = {"value": expr}
    found = [i for i in run(wf) if i.code == "expression-unknown-node"]
    assert len(found) == 1 and found[0].level == "error" and found[0].node == "Shape"


def test_expression_pointing_at_existing_node_and_in_code_node():
    wf = good()
    wf["nodes"].append(node("Code", "n8n-nodes-base.code", {"jsCode": "return $('Fetch').all();"}, version=2))
    wf["connections"].update(link("Shape", "Code"))
    assert run(wf) == []
    wf["nodes"][-1]["parameters"]["jsCode"] = "return $('Fech').all();"
    assert "expression-unknown-node" in codes(wf)


def test_no_trigger_and_unreachable_nodes():
    wf = workflow([node("A"), node("B")], link("A", "B"))
    assert "no-trigger" in codes(wf)
    wf = good()
    wf["nodes"].append(node("Orphan"))
    unreachable = [i for i in run(wf) if i.code == "unreachable-node"]
    assert [i.node for i in unreachable] == ["Orphan"]
    wf["nodes"][-1]["disabled"] = True
    assert "unreachable-node" not in codes(wf)


def test_sticky_notes_and_ai_sub_nodes_are_not_unreachable():
    wf = good()
    wf["nodes"] += [node("Note", "n8n-nodes-base.stickyNote", version=1),
                    node("Agent", "@n8n/n8n-nodes-langchain.agent", version=2),
                    node("Model", "@n8n/n8n-nodes-langchain.lmChatOpenAi", version=1.2)]
    wf["connections"]["Shape"] = {"main": [[{"node": "Agent", "type": "main", "index": 0}]]}
    wf["connections"]["Model"] = {"ai_languageModel": [[{"node": "Agent", "type": "ai_languageModel", "index": 0}]]}
    assert "unreachable-node" not in codes(wf)


def test_trigger_detection_for_unknown_community_nodes():
    wf = workflow([node("T", "n8n-nodes-community.fooTrigger"), node("A")], link("T", "A"))
    assert "no-trigger" not in codes(wf)


def test_node_types_and_versions():
    wf = good()
    wf["nodes"][2]["type"] = "n8n-nodes-base.sett"
    assert "unknown-core-node" in codes(wf)
    wf = good()
    wf["nodes"][1]["typeVersion"] = 99
    assert "unknown-node-version" in codes(wf)
    wf = good()
    wf["nodes"].append(node("Old", "n8n-nodes-base.function"))
    wf["connections"].update(link("Shape", "Old"))
    dep = [i for i in run(wf) if i.code == "deprecated-node"]
    assert dep and "n8n-nodes-base.code" in dep[0].message
    wf["nodes"][-1]["type"] = "n8n-nodes-base.start"
    assert "manualTrigger" in [i.message for i in run(wf) if i.code == "unknown-core-node"][0]


def test_legacy_hidden_node_is_info_only():
    wf = good()
    wf["nodes"].append(node("Lists", "n8n-nodes-base.itemLists", version=3))
    wf["connections"].update(link("Shape", "Lists"))
    assert codes(wf, "info") == ["legacy-node"] and codes(wf, "warning") == []


def test_community_node_types_are_left_alone():
    wf = good()
    wf["nodes"].append(node("X", "n8n-nodes-somebody.thing"))
    wf["connections"].update(link("Shape", "X"))
    assert run(wf) == []


@pytest.mark.parametrize("params", [
    {"headerParameters": {"parameters": [{"name": "Authorization", "value": "Bearer abcdefghijklmnop1234567890"}]}},
    {"headerParameters": {"parameters": [{"name": "X-API-Key", "value": "k_live_8f3a9c1d22"}]}},
    {"queryParameters": {"parameters": [{"name": "api_key", "value": "abc12345def"}]}},
    {"apiKey": "plainsecretvalue"},
    {"body": "token=ghp_" + "a1B2c3D4e5" * 4},
    {"url": "https://user:hunter2pw@db.example.com/x"},
    {"jsCode": "const k = 'AKIA" + "ABCDEFGHIJKLMNOP" + "';"},
])
def test_hardcoded_secrets_are_errors_and_masked(params):
    wf = good()
    wf["nodes"][1]["parameters"].update(params)
    found = [i for i in run(wf) if i.code == "hardcoded-secret"]
    assert found and found[0].level == "error"
    for i in found:
        for full in ("abcdefghijklmnop1234567890", "k_live_8f3a9c1d22", "abc12345def", "plainsecretvalue", "hunter2pw", "ABCDEFGHIJKLMNOP"):
            assert full not in i.message


@pytest.mark.parametrize("params", [
    {"headerParameters": {"parameters": [{"name": "Authorization", "value": "={{ 'Bearer ' + $json.token }}"}]}},
    {"headerParameters": {"parameters": [{"name": "Authorization", "value": "Bearer <YOUR_TOKEN>"}]}},
    {"headerParameters": {"parameters": [{"name": "Accept", "value": "application/json"}]}},
    {"apiKey": "={{ $json.key }}"}, {"apiKey": "short"}, {"password": "your-password-here"},
    {"url": "https://user:password@example.com"} if False else {"url": "https://api.example.com/v1"},
])
def test_expressions_placeholders_and_normal_values_are_not_secrets(params):
    wf = good()
    wf["nodes"][1]["parameters"].update(params)
    assert "hardcoded-secret" not in codes(wf)


def test_secret_patterns_directly():
    assert secrets.find_in_text("sk-" + "A" * 40)[0][0] == "OpenAI-style API key"
    assert secrets.find_in_text("hooks.slack.com/services/T01234ABC/B01234ABC/" + "a" * 24)[0][0] == "Slack webhook URL"
    assert secrets.find_in_text("nothing to see") == []
    assert secrets.mask("abcdefghijkl") == "abcd***" and secrets.mask("short") == "***"


def test_webhook_authentication_and_insecure_urls():
    wf = good()
    wf["nodes"][0] = node("Hook", "n8n-nodes-base.webhook", {"path": "x"}, version=2)
    wf["connections"] = link("Hook", "Fetch", "Shape")
    assert "webhook-no-auth" in codes(wf)
    wf["nodes"][0]["parameters"]["authentication"] = "headerAuth"
    assert "webhook-no-auth" not in codes(wf)
    wf["nodes"][1]["parameters"]["url"] = "http://api.example.com/x"
    assert "insecure-url" in codes(wf)
    wf["nodes"][1]["parameters"]["url"] = "http://localhost:5678/x"
    assert "insecure-url" not in codes(wf)


def test_pinned_data():
    wf = good()
    wf["pinData"] = {"Fetch": [{"json": {"id": 1}}]}
    assert codes(wf) == ["pindata-present"]
    wf["pinData"] = {"Fetch": [{"json": {"email": "jane.doe@acme-corp.io"}}]}
    assert codes(wf) == ["pindata-sensitive"]
    wf["pinData"] = {"Fetch": [{"json": {"email": "a@example.com"}}]}
    assert codes(wf) == ["pindata-present"]


def test_error_handling_hint():
    wf = good()
    wf["settings"] = {}
    assert codes(wf) == ["no-error-handling"]
    wf["nodes"][1]["onError"] = "continueErrorOutput"
    assert codes(wf) == []
    wf["nodes"][1].pop("onError")
    wf["nodes"].append(node("Err", "n8n-nodes-base.errorTrigger"))
    assert codes(wf) == []


def test_input_shapes():
    wf = good()
    assert len(as_workflows([wf, copy.deepcopy(wf)], "f")) == 2
    assert as_workflows([wf, wf], "f")[1].name == "t [1]"
    assert as_workflows({"id": 5, "workflow": wf}, "f")[0].nodes
    assert as_workflows({"hello": 1}, "f") == [] and as_workflows([1, "x"], "f") == []
    assert as_workflows({"nodes": [{"name": "A"}, 5], "connections": None}, "f")[0].connections == {}


def test_malformed_nodes_do_not_crash():
    wf = workflow([{"name": "A"}, {"type": "n8n-nodes-base.set"}, node("B", params={"x": [1, None, {"y": 2}]})],
                  {"A": {"main": "oops"}, "B": {"main": [[{"node": 7}], None]}, "C": 5})
    assert any(i.code == "node-without-type" for i in run(wf))


def test_cheerio_selectors_and_sticky_notes_are_not_node_references():
    wf = good()
    wf["nodes"].append(node("Scrape", "n8n-nodes-base.code", {"jsCode": "const $ = cheerio.load(x); $('main').text(); $('#id').attr('a'); $('div.card').each(f);"}, version=2))
    wf["nodes"].append(node("Note", "n8n-nodes-base.stickyNote", {"content": "use $('Old Name').item.json.id here"}, version=1))
    wf["connections"].update(link("Shape", "Scrape"))
    assert "expression-unknown-node" not in codes(wf)
    wf["nodes"][-2]["parameters"]["jsCode"] = "return $('Old Name').first().json;"
    assert "expression-unknown-node" in codes(wf)


@pytest.mark.parametrize("value", ["Bearer abc", "Bearer ${token}", "Bearer [token]", "Bearer $json.t", "Key {key}", "MY_API_KEY", "Bearer MY_API_KEY"])
def test_short_templated_and_constant_like_values_are_not_secrets(value):
    wf = good()
    wf["nodes"][1]["parameters"]["headerParameters"] = {"parameters": [{"name": "Authorization", "value": value}]}
    assert "hardcoded-secret" not in codes(wf)
