# Changelog

Dates are Asia/Shanghai.

## [0.2.0] - 2026-11-30
- New rule `missing-credential` (warning): a node that needs a credential has none. Requirements come from the n8n 2.49.8 node descriptions: credentials that are always required, or required for a simple `authentication`-style setting, using the setting's default when the export leaves it out. Nodes with an expression in that setting, more complex conditions, or some other credential are skipped.
- `--template`: for shareable templates, where credentials are removed on purpose; `missing-credential` becomes info.
- Per-node ignores: a line `n8n-lint-ignore: rule-a, rule-b` (or a bare `n8n-lint-ignore`) in a node's Notes skips those findings for that node only. Ignores that match nothing are reported as `unused-ignore` (info).
- Node data regenerated from the same n8n 2.49.8 packages with the credential requirements added; the existing type, version and flag data is unchanged. `scripts/gen_node_data.py` writes the new fields.
- docs/EVAL.md: counts for `missing-credential` on the same public archive. 12 new tests (65 in total).

## [0.1.0] - 2026-11-29
- 16 rules over workflow JSON: connections, expressions, names, secrets, webhooks, reachability, node types, URLs, pinned data.
- Text, JSON and GitHub annotation output; `--strict`, `--level`, `--ignore`.
- Node snapshot from n8n 2.49.8; evaluation notes in docs/EVAL.md.
