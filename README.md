> **Need to catch a broken n8n workflow before it reaches production, or before you share it? Start here.**
> n8n-workflow-lint reads exported workflow JSON and reports dangling connections, expressions that point at deleted nodes, hard-coded secrets, open webhooks and deprecated nodes. Offline, no dependencies, exit code for CI.

<div align="center">

# n8n-workflow-lint

**Static checks for n8n workflow JSON, for pull requests and template sharing.**

[![CI](https://github.com/purkat0301-sys/n8n-workflow-lint/actions/workflows/ci.yml/badge.svg)](https://github.com/purkat0301-sys/n8n-workflow-lint/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-3776AB.svg)](pyproject.toml)
[![Dependencies: 0](https://img.shields.io/badge/dependencies-0-brightgreen.svg)](pyproject.toml)

<img src="docs/broken.svg" alt="n8n-workflow-lint listing errors and warnings for a broken example workflow" width="900">

<sub>Real output on the made-up workflow in <a href="examples">examples/</a>, made with <a href="https://github.com/purkat0301-sys/readme-shots">readme-shots</a>. See also <a href="https://github.com/purkat0301-sys/n8n-workflow-diagram">n8n-workflow-diagram</a> to draw a workflow.</sub>

</div>

---

## Why

The n8n editor is good at showing a workflow while you build it. It does not stop you committing a file where someone renamed a node and
three expressions still say `$('Old Name')`, where a header holds a live API key, or where the pinned test data contains real customer emails.
Those mistakes are visible in the JSON, so a linter can find them in CI.

## Quick start

```bash
pip install git+https://github.com/purkat0301-sys/n8n-workflow-lint

n8n-workflow-lint workflows/            # every .json under the folder
n8n-workflow-lint my-flow.json --strict # warnings fail too
```

It accepts a workflow export, a list of workflows (as `n8n export:workflow` writes), or the `{"workflow": ...}` shape of the n8n.io template API. In a folder, JSON files that are not workflows are skipped and counted.

## What it checks

| Rule | Level | Meaning |
|---|---|---|
| `connection-unknown-node` | error | A connection starts or ends at a node name that is not in the file |
| `expression-unknown-node` | error | `$('Name')`, `$node["Name"]` or `$items("Name")` points at a node that does not exist |
| `duplicate-node-name` | error | Two nodes share a name |
| `hardcoded-secret` | error | Known token shapes (cloud, Git hosting, chat, payment, JWT, private keys, `://user:password@`) or secret-looking fields (`Authorization`, `x-api-key`, `password`, ...) holding a literal. Output is always masked |
| `webhook-no-auth` | warning | A Webhook node with authentication set to none |
| `unreachable-node` | warning | A node nothing connects to (sticky notes, triggers, disabled nodes and AI sub-nodes are exempt) |
| `no-trigger` | warning | No trigger node, so the workflow cannot be activated |
| `deprecated-node`, `unknown-core-node`, `unknown-node-version` | warning | Node types and versions compared with a snapshot of n8n 2.49.8 |
| `insecure-url` | warning | HTTP Request to plain `http://` (not localhost) |
| `pindata-sensitive` | warning | Pinned test data that contains email addresses or token-like secrets |
| `missing-credential` | warning | A node that n8n 2.49.8 says always needs a credential (or needs one for the authentication setting it has) has no credential at all. With `--template` it is info, because shared templates drop credentials on purpose |
| `legacy-node`, `pindata-present`, `no-error-handling`, `unused-ignore` | info | Shown with `--level info` |

Literals that are expressions (`={{ ... }}`), placeholders (`<YOUR_KEY>`, `changeme`), templates or `CONSTANT_LIKE_NAMES` are not reported as secrets.

## Use it in CI

```yaml
- run: pip install git+https://github.com/purkat0301-sys/n8n-workflow-lint
- run: n8n-workflow-lint workflows/ --format github
```

## Silence one node

Write a line in the node's **Notes** (node settings in n8n), and only that node's finding is skipped; the rest of the workflow is still checked:

```text
n8n-lint-ignore: webhook-no-auth
```

List several codes with commas; a bare `n8n-lint-ignore` skips every rule for that node. An ignore that matches nothing (for example a typo) is reported as `unused-ignore` (info).

Options: `--strict`, `--level error|warning|info`, `--ignore rule,rule`, `--template`, `--format text|json|github`. Exit codes: `0` clean, `1` errors (or warnings with `--strict`), `2` unreadable input or nothing to check.

## What was measured

[docs/EVAL.md](docs/EVAL.md) has the numbers. In short, on 10,439 public community workflows (used for measurement only, not included here):

- Findings per rule are listed there as **counts**, with no claim about how many are wrong. Running it on that archive exposed three groups of false alarms, now fixed and tested.
- 2,000 sampled workflows were broken in seven mechanical ways (renamed node, deleted node, missing reference, planted token, ...) and the expected rule fired every time; harmless look-alikes caused 0 false alarms in 4 control sets. This checks the code on real file shapes. It is not a precision or recall estimate for real mistakes.
- 65 unit tests, on Python 3.10 to 3.13.

## Limits

- It reads files, not a running n8n. `missing-credential` only sees whether a node references a credential, not whether that credential exists or works; it skips nodes whose credential choice depends on settings it cannot read (expressions, complex conditions) and nodes that have some other credential.
- Node data is a snapshot of n8n 2.49.8 (`scripts/gen_node_data.py` regenerates it). Community nodes are left alone; very new core nodes may show as `unknown-core-node`.
- Secret detection is pattern based. It will miss secrets with no recognizable shape and may flag a harmless value; `--ignore hardcoded-secret` and an issue report are the escape hatches.
- Expression checks find the common `$('Name')` forms, not names built dynamically.

## Compared with other options

- **[flowproof](https://github.com/malharlakdawala/flowproof)** (TypeScript) describes lint plus generated branch-coverage tests for n8n workflows. **[n8n-antipatterns](https://github.com/lorenzespinosa/n8n-antipatterns)** is a catalog of common mistakes, not a tool. Both were found by GitHub search on 2026-11-29 and not run.
- This tool is narrower and offline: rules you can run in a pre-commit hook or CI step with no dependencies, plus measured behaviour on a large public set.

## Develop

```bash
python -m pip install -r requirements-dev.txt -e .
python -m pytest
```

Dependencies are pinned in `requirements-dev.txt`, and the workflow actions are pinned to commit SHAs. Plan: [ROADMAP.md](ROADMAP.md). Changes: [CHANGELOG.md](CHANGELOG.md).

## License

MIT, see [LICENSE](LICENSE). The n8n node data is a list of node type names and versions generated from the n8n package.
