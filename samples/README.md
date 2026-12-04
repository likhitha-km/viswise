# Sample outputs

Produced by `make pipeline` (`python -m app.cli pipeline`). Each folder holds one generated test and its evaluation.

| Folder | Tasks | Set aside | Integrity | Cost (USD) | Verdicts |
|---|---|---|---|---|---|
| [warehouse](warehouse/FINDINGS.md) | 173 | 0 | 36/36 | 0.0000 | Always says safe: not ready (35% right); Random guesser: not ready (33% right) |
| [dock](dock/FINDINGS.md) | 165 | 0 | 36/36 | 0.0000 | Always says safe: not ready (35% right); Random guesser: not ready (24% right) |
| [production](production/FINDINGS.md) | 178 | 0 | 36/36 | 0.0000 | Always says safe: not ready (36% right); Random guesser: not ready (25% right) |

Inside each folder:

* `test/tasks.jsonl` every task with its reference answer, evidence and quality-gate result
* `test/images/` the rendered scenes, `test/scenes.json` the scene graphs the answers are proven from
* `test/quality.json` quality gate, dataset checks and integrity check
* `results.csv`, `results.json` every model answer, score and failure label
* `summary.json` all metrics, `report.json` the frozen readiness report, `FINDINGS.md` a readable summary
