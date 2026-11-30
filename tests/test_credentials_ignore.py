from conftest import good, link, node, workflow

from n8n_workflow_lint.cli import main
from n8n_workflow_lint.rules import as_workflows, check, node_ignores, required_credentials


def run(obj, template=False):
    return check(as_workflows(obj, "t")[0], template)


def flow(*extra):
    nodes = [node("Manual", "n8n-nodes-base.manualTrigger"), *extra]
    return workflow(nodes, link("Manual", *[n["name"] for n in extra]), settings={"errorWorkflow": "x"})


def test_unconditional_credential_missing_is_a_warning():
    issues = run(flow(node("Notify", "n8n-nodes-base.telegram", {"chatId": "1"}, version=1.2)))
    mc = [i for i in issues if i.code == "missing-credential"]
    assert len(mc) == 1 and mc[0].level == "warning" and "telegramApi" in mc[0].message and mc[0].node == "Notify"


def test_credential_present_is_clean():
    n = node("Notify", "n8n-nodes-base.telegram", version=1.2, credentials={"telegramApi": {"id": "", "name": "bot"}})
    assert not [i for i in run(flow(n)) if i.code == "missing-credential"]


def test_condition_follows_the_authentication_parameter_and_its_default():
    # Slack v2.2: default authentication is accessToken -> slackApi
    assert required_credentials(node("S", "n8n-nodes-base.slack", version=2.2)) == ["slackApi"]
    assert required_credentials(node("S", "n8n-nodes-base.slack", {"authentication": "oAuth2"}, version=2.2)) == ["slackOAuth2Api"]
    # set by an expression: unknown, so nothing is required
    assert required_credentials(node("S", "n8n-nodes-base.slack", {"authentication": "={{ $json.a }}"}, version=2.2)) == []


def test_optional_or_conditional_credentials_do_not_fire():
    # HTTP Request 4.2 needs a credential only when authentication / SSL options say so
    assert required_credentials(node("H", "n8n-nodes-base.httpRequest", {"url": "https://x.example"}, version=4.2)) == []
    assert required_credentials(node("H", "n8n-nodes-base.httpRequest", {"provideSslCertificates": True}, version=4.2)) == ["httpSslAuth"]
    assert required_credentials(node("Set", "n8n-nodes-base.set", version=3.4)) == []
    # unknown version or unknown type: no claim
    assert required_credentials(node("T", "n8n-nodes-base.telegram", version=99)) == []
    assert required_credentials(node("T", "community.thing", version=1)) == []


def test_other_credential_set_and_disabled_nodes_are_left_alone():
    other = node("S", "n8n-nodes-base.slack", version=2.2, credentials={"slackOAuth2Api": {"id": "1", "name": "x"}})
    off = node("T", "n8n-nodes-base.telegram", version=1.2, disabled=True)
    assert not [i for i in run(flow(other, off)) if i.code == "missing-credential"]


def test_tool_variant_uses_base_node_credentials():
    assert required_credentials(node("T", "n8n-nodes-base.telegramTool", version=1.2)) == ["telegramApi"]


def test_template_mode_downgrades_to_info():
    issues = run(flow(node("Notify", "n8n-nodes-base.telegram", version=1.2)), template=True)
    assert [i.level for i in issues if i.code == "missing-credential"] == ["info"]


def test_notes_ignore_specific_codes():
    hook = node("Hook", "n8n-nodes-base.webhook", {"path": "x"}, version=2, notes="Public on purpose.\nn8n-lint-ignore: webhook-no-auth")
    wf = workflow([hook, node("Next", version=3.4)], link("Hook", "Next"))
    assert "webhook-no-auth" not in {i.code for i in run(wf)}
    hook["notes"] = "nothing here"
    assert "webhook-no-auth" in {i.code for i in run(wf)}


def test_bare_ignore_silences_the_node_but_not_others():
    wf = good()
    wf["nodes"] += [node("Orphan A", notes="n8n-lint-ignore"), node("Orphan B")]
    found = {(i.code, i.node) for i in run(wf)}
    assert ("unreachable-node", "Orphan B") in found and ("unreachable-node", "Orphan A") not in found


def test_unused_or_misspelled_ignore_is_reported_as_info():
    wf = good()
    wf["nodes"][1]["notes"] = "n8n-lint-ignore: insecure-url, webhok-no-auth"
    unused = [i for i in run(wf) if i.code == "unused-ignore"]
    assert [i.level for i in unused] == ["info", "info"] and all(i.node == "Fetch" for i in unused)
    assert {u.message.split("'")[1] for u in unused} == {"insecure-url", "webhok-no-auth"}


def test_node_ignores_parsing():
    assert node_ignores({"notes": "x\nN8N-LINT-IGNORE: A-b , c\nn8n-lint-ignore: d"}) == {"a-b", "c", "d"}
    assert node_ignores({"notes": "n8n-lint-ignore"}) == {"*"}
    assert node_ignores({"notes": "no marker"}) is None and node_ignores({}) is None


def test_cli_template_flag(write, capsys):
    p = write("w.json", flow(node("Notify", "n8n-nodes-base.telegram", version=1.2)))
    assert main([str(p), "--strict"]) == 1
    assert "missing-credential" in capsys.readouterr().out
    assert main([str(p), "--strict", "--template"]) == 0
