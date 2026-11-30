# What was measured

Run on 2026-11-29 with `eval/run_eval.py`, on a local copy of a public archive of n8n.io community templates
(github.com/nusquama/n8nworkflows.xyz, 10,439 workflow files). Each workflow there keeps its author's own license, so the files
are used for measurement only: they are not in this repository, nothing from them was copied or adapted, and only counts are published here.

## 1. Findings on the unmodified files

| Rule | Level | Findings | Workflows |
|---|---|---:|---:|
| `expression-unknown-node` | error | 655 | 272 |
| `hardcoded-secret` | error | 207 | 134 |
| `connection-unknown-node` | error | 249 | 48 |
| `duplicate-node-name` | error | 37 | 11 |
| `webhook-no-auth` | warning | 2,221 | 1,855 |
| `unreachable-node` | warning | 1,278 | 558 |
| `deprecated-node` | warning | 719 | 380 |
| `pindata-sensitive` | warning | 193 | 193 |
| `insecure-url` | warning | 190 | 78 |
| `unknown-core-node` | warning | 83 | 48 |
| `unknown-node-version` | warning | 65 | 22 |
| `no-trigger` | warning | 59 | 59 |
| `missing-credential` (added 2026-11-30) | warning | 20,372 | 3,521 |

`missing-credential` was counted on 2026-11-30 on the same local copy. Community templates are usually shared with credentials removed,
so most of these findings are expected for this archive; that is why `--template` turns the rule into info. The count says how often the
rule fires on template-style files, not how many are mistakes.

These are counts of what the rules report, not a measured precision. Nobody labelled the findings as right or wrong.
Running the first version on this archive did expose false alarms that are now fixed and covered by tests:

- n8n's `<name>Tool` node variants were reported as unknown node types (about 6,000 findings).
- `$('selector')` calls inside Code nodes (HTML parsing, not node references) and text in sticky notes were reported as references to missing nodes.
- Values such as `Bearer ${token}`, `{{ ... }}` templates and `CLIENT_SECRET`-style constants were reported as secrets.

Expect other false alarms on workflows that look different from this archive, and please report them.

## 2. Mechanical mutations

2,000 workflows with at least 3 nodes and no error-level finding were sampled (seed 1). Each was broken in one mechanical way, so the
expected rule is known by construction and nobody wrote labels.

| Mutation | Expected rule | Fired |
|---|---|---:|
| rename a connected node, leave the connections | `connection-unknown-node` | 1997 / 1997 |
| delete a connected node | `connection-unknown-node` | 1997 / 1997 |
| give a node another node's name | `duplicate-node-name` | 1997 / 1997 |
| add an expression `$('Zz Missing Node').item...` | `expression-unknown-node` | 1997 / 1997 |
| add `Authorization: Bearer <random 32 chars>` | `hardcoded-secret` | 1997 / 1997 |
| add a GitHub-style token to a parameter | `hardcoded-secret` | 1997 / 1997 |
| add an AWS-style access key id to a parameter | `hardcoded-secret` | 1997 / 1997 |

(The other 3 of the 2,000 had no connected node to mutate.) This shows the rules fire on the shapes of real files without crashing. It does not
measure how many real mistakes exist or how many findings are wrong, and it tests only token shapes the rules already know.

## 3. Controls

Harmless look-alikes added to the same sample; any error-level finding would be a false alarm.

| Control | False alarms |
|---|---:|
| `Authorization` header holding an expression | 0 / 1997 |
| `x-api-key` set to `<YOUR_API_KEY>` | 0 / 1997 |
| expression pointing at a node that exists | 0 / 1997 |
| cheerio-style `$('div.card')` in a Code node | 0 / 1997 |

## Reproduce

```bash
python eval/run_eval.py <folder with workflow .json files> --sample 2000 --seed 1
```
