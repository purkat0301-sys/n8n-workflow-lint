import json
from pathlib import Path

import pytest
from conftest import good, link, node, workflow

from n8n_workflow_lint.cli import main

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def broken():
    wf = good()
    wf["nodes"][1]["parameters"]["headerParameters"] = {"parameters": [{"name": "Authorization", "value": "Bearer abcdefghijklmnop1234567890"}]}
    return wf


def test_clean_file_exits_zero(write, capsys):
    assert main([str(write("a.json", good()))]) == 0
    assert "1 workflow(s) checked: 1 clean, 0 error(s), 0 warning(s)" in capsys.readouterr().out


def test_errors_exit_one_and_strict_covers_warnings(write, capsys):
    assert main([str(write("b.json", broken()))]) == 1
    wf = good()
    wf["nodes"].append(node("Orphan"))
    p = write("w.json", wf)
    assert main([str(p)]) == 0 and main([str(p), "--strict"]) == 1


def test_secret_is_never_printed(write, capsys):
    main([str(write("b.json", broken()))])
    out = capsys.readouterr().out
    assert "hardcoded-secret" in out and "abcdefghijklmnop1234567890" not in out


def test_folder_skips_non_workflow_json_and_reads_lists(write, capsys):
    write("one/flow.json", good())
    write("one/meta.json", {"author": "x"})
    write("one/broken.json", "{not json")
    write("one/many.json", [good(), good()])
    assert main([str(write("one/flow.json", good()).parent)]) == 0
    assert "3 workflow(s) checked, 2 non-workflow file(s) skipped" in capsys.readouterr().out


def test_explicit_bad_inputs_exit_two(write, capsys, tmp_path):
    assert main([str(write("m.json", {"a": 1}))]) == 2
    assert main([str(write("x.json", "{oops"))]) == 2
    assert main([str(tmp_path / "missing.json")]) == 2
    empty = tmp_path / "empty"
    empty.mkdir()
    assert main([str(empty)]) == 2
    assert "no workflow files found" in capsys.readouterr().err


def test_ignore_and_level(write, capsys):
    wf = broken()
    p = write("b.json", wf)
    assert main([str(p), "--ignore", "hardcoded-secret"]) == 0
    capsys.readouterr()
    wf = good()
    wf["settings"] = {}
    p = write("i.json", wf)
    main([str(p)])
    assert "no-error-handling" not in capsys.readouterr().out
    main([str(p), "--level", "info"])
    assert "no-error-handling" in capsys.readouterr().out


def test_json_and_github_formats(write, capsys):
    p = write("b.json", broken())
    main([str(p), "--format", "json"])
    data = json.loads(capsys.readouterr().out)
    assert data["workflows_checked"] == 1 and data["errors"] == 1
    assert data["results"][0]["issues"][0]["code"] == "hardcoded-secret"
    main([str(p), "--format", "github"])
    line = capsys.readouterr().out.strip()
    assert line.startswith("::error file=") and "title=n8n-workflow-lint hardcoded-secret::" in line and "abcdefghijklmnop" not in line


def test_color_only_when_forced(write, capsys, monkeypatch):
    p = write("b.json", broken())
    monkeypatch.delenv("FORCE_COLOR", raising=False)
    monkeypatch.delenv("NO_COLOR", raising=False)
    main([str(p)])
    assert "\x1b[" not in capsys.readouterr().out
    monkeypatch.setenv("FORCE_COLOR", "1")
    main([str(p)])
    assert "\x1b[31m" in capsys.readouterr().out


def test_version(capsys):
    with pytest.raises(SystemExit):
        main(["--version"])
    assert "n8n 2.49.8" in capsys.readouterr().out


def test_example_files(capsys, monkeypatch):
    monkeypatch.delenv("FORCE_COLOR", raising=False)
    assert main([str(EXAMPLES / "clean-lead-intake.json")]) == 0
    capsys.readouterr()
    assert main([str(EXAMPLES / "broken-order-sync.json")]) == 1
    out = capsys.readouterr().out
    for code in ("connection-unknown-node", "expression-unknown-node", "hardcoded-secret", "webhook-no-auth", "deprecated-node", "unreachable-node"):
        assert code in out
