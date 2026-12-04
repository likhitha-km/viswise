# Validation evidence

Everything here can be reproduced with `make validate` (or `docker compose run --rm tests` and `docker compose run --rm pipeline`). Logs from the last run are in `samples/validation/`.

## 1. Automated tests

`backend/tests`: 48 tests, all passing (`samples/validation/tests.log`).

| Group | What it proves |
|---|---|
| Determinism | Same seed gives the same questions and byte-identical images; a different seed gives different ones; rebuilding a test with the same repeat code reproduces its fingerprint through the full API |
| Ground truth | Every reference answer that passed the gate is recomputed from the scene and matches; changing the forklift separation parameter changes which workers are in violation |
| Quality gate | At least 90% of generated tasks pass; a tampered image fails the render check; tasks the text-only check sets aside leave the ready count and appear in the set-aside reasons |
| Integrity check | Every planted fault in a sample of valid tasks is caught |
| Scorer oracle and mutants | Replying with the reference answer scores 1.0 on every task; replying with a deliberately wrong answer is scored wrong on every task |
| Parser | JSON, fenced JSON, JSON inside prose, empty replies and refusals are each classified correctly |
| Statistics | Wilson interval contains the rate; McNemar is symmetric, significant for a lopsided split, not significant for an even one |
| Workflow | Sign-up, invitations for each role, test build, evaluation, verdicts, exports, report sharing and revocation |
| Roles | Viewer cannot build; reviewer and engineer cannot set the model key; engineer cannot change the spending limit; reviewer cannot invite |
| Reviews | A flag requires a note and sets the task aside; locked tests refuse reviews |
| Inspector | The reference answer is never sent before the person answers; the session finishes |
| Photo tests | Uploaded photos lose location and camera data; duplicates, non-images and tiny images are refused; large photos are scaled down; viewers cannot upload; the person who gave an answer cannot confirm it; only confirmed answers are scored; a missed hazard in a photo counts against the model; locking gives a fingerprint and freezes the photos |
| Other services | A fake OpenAI-style service that rejects the thinking switch and max_tokens is connected; non-http, link-local and metadata addresses and wrong keys are refused; only owners connect; embedding models are left out; the client adapts its request and the check passes; an evaluation runs through it and is costed; removing the connection keeps models with results, turned off |
| Angled camera | Angled tasks pass the quality gate; no metric estimate questions are asked without a scale bar; every floor point maps inside the image and nearer floor is drawn larger; angled renders and the haze, dirty lens and compressed video conditions are byte-identical on repeat; a person hidden behind a nearer person fails the pixel probe |
| Difficulty mix | With all three views and all eight conditions on, the spread of easy to expert tasks stays within the allowed distance of the request |
| Real-world check | Identical rankings on generated and photo results agree with rank agreement 1; reversed rankings disagree with −1; reference models are left out; gaps that chance could explain are not counted as an order; fewer than 10 photo answers give no verdict; a hazard the generated scenes make look easier is flagged |
| Report layout | Cover details, own fields, sections, models and columns are saved; unknown columns and models are dropped; viewers cannot change them; CSV and JSON downloads follow the layout |
| Isolation | Another workspace gets 404 for tests, images and evaluations | (and for photo tests, photos and questions)
| Request security | Writes without the app header are refused; anonymous calls get 401; CSP and nosniff headers are present |
| Accounts | Weak passwords rejected; six wrong passwords give one generic answer, the seventh attempt locks the account; the last owner cannot be demoted; out-of-range rule parameters are rejected |

The same API flow was also run against **Postgres with two separate worker processes**: 29 of 29 end-to-end checks passed with no errors in any log, and a job created by a user was claimed by a standalone worker.

## 2. Quality gate on the sample tests

From `samples/*/test/quality.json` (30 scenes each, all eight conditions, all three views, all question types, all twin kinds):

| Test | Tasks | Scene | Image | Labels | Answer re-derived | No knife edge | Unique | Balance | Twins | Difficulty mix |
|---|---|---|---|---|---|---|---|---|---|---|
| Warehouse | 173 | 173/173 | 173/173 | 173/173 | 173/173 | 173/173 | 173/173 | ok | 53/53 | ok |
| Loading dock | 165 | 165/165 | 165/165 | 165/165 | 165/165 | 165/165 | 165/165 | ok | 45/45 | ok |
| Production floor | 178 | 178/178 | 178/178 | 178/178 | 178/178 | 178/178 | 178/178 | ok | 58/58 | ok |

No task was set aside in these runs, because the generator avoids the known failure modes up front: while building a scene it moves any person or object that sits too close to a rule's limit, and it re-samples scenes it cannot fix. The gate is still the authority on every task, and section 3 shows that it rejects what it should. The "needs the image" check runs whenever a Nebius AI Factory key is present and removes any task a text-only model answers correctly without the image. In these runs it removed 25, 32 and 40 tasks, leaving 148, 133 and 138 tasks that need the image (each sample has overhead, angled and plan tasks).

## 3. Integrity (mutation) check

Before any test is used, the product copies 36 valid tasks, breaks each copy in one of six ways and runs the quality gate on the broken copies. Results on the three sample tests:

| Planted fault | Warehouse | Loading dock | Production floor |
|---|---|---|---|
| Reference answer changed | 6/6 | 6/6 | 6/6 |
| Object moved without redrawing the image | 6/6 | 6/6 | 6/6 |
| Image file damaged | 6/6 | 6/6 | 6/6 |
| Task copied twice | 6/6 | 6/6 | 6/6 |
| Worker placed exactly on a limit | 6/6 | 6/6 | 6/6 |
| Question names an object that does not exist | 6/6 | 6/6 | 6/6 |
| **Total** | **36/36** | **36/36** | **36/36** |

The same check runs for every test built in the product and is shown on the test's overview and in its report.

## 4. Reference models prove the metrics separate guessing from seeing

| Test | Model | Right (95% range) | Hazards caught | False alarms | Twin consistency | Verdict |
|---|---|---|---|---|---|---|
| Warehouse | Always says safe | 28% (22 to 36) | 0% | 0% | 12% | not ready |
| Warehouse | Random guesser | 30% (24 to 37) | 24% | 52% | 4% | not ready |
| Loading dock | Always says safe | 28% (21 to 35) | 0% | 0% | 15% | not ready |
| Loading dock | Random guesser | 28% (22 to 35) | 28% | 52% | 13% | not ready |
| Production floor | Always says safe | 33% (27 to 40) | 0% | 0% | 19% | not ready |
| Production floor | Random guesser | 29% (23 to 36) | 28% | 51% | 10% | not ready |

What this shows:

* Both trivial policies sit near 30%, far from any useful level, and are judged not ready.
* "Always says safe" scores a perfect false-alarm rate and catches nothing, which is why the verdict needs both hazard catch rate and false alarms; neither alone can be gamed.
* Twin consistency stays low for both: guessing cannot keep answers consistent across twins.
* The McNemar test finds no real difference between the two guessers on any test (p = 0.79, 1.0, 0.41), as it should.

Results for vision models on Nebius AI Factory are produced by `make pipeline-live` and land in the same files.

## 5. Failure cases

Failure examples with images are in each `samples/*/FINDINGS.md` and `report.json`, and can be browsed in the product (Evaluation, Mistakes). Each failure is labelled (missed hazard, false alarm, wrong person or object, miscount, measurement error, cut through obstacles, invented object, incomplete inspection, wrong priority, unusable answer, declined, no response) and opens on the image with the evidence drawn: the separation circle around the forklift, the measured line, the walking route, the zone in front of an exit.

## 6. Manual fixes made during development

Every problem below was found by the automated checks or by driving the product, then fixed in code. Nothing in the samples was edited by hand.

| Found by | Problem | Fix |
|---|---|---|
| Render gate | Pixel probes for high-visibility vests landed on the helmet for some worker headings, so a few correct tasks failed "image matches the scene" | Probe position follows the worker's heading (`render.probe`); 92 of 92 probe cases now pass |
| Smoke test | Accuracy aggregation used an invalid SQL cast | Replaced with a typed cast |
| Smoke test | Reviewer could not review the demo test because it was correctly locked | Demo now includes an unlocked test for reviewing |
| Tests | Pillow warned that the image mode argument is going away | Mode is now inferred from the array type |
| Postgres run | Web and worker processes creating tables at the same moment collided | Schema creation is serialised with a Postgres advisory lock |
| Browser run | Home statistics could stay at zero when data arrived after the first paint | The in-view hook now attaches as soon as the element exists |
| Browser run | Linked cards lost their row and column layout | Layout helpers now apply to linked cards |
| Browser run | Report examples showed raw data instead of readable answers | Examples now carry their answer format |
| Review | A model that failed only on false alarms was told it "misses hazards" | The headline now names the actual reason |
| Browser run | A signed-out visitor produced a console error on every public page | Signed-out state is answered without an error |

## 7. Reproducing

```bash
make test                                   # 48 tests
make pipeline                               # three sample tests and findings, about 80 s
cd backend && PYTHONPATH=. ../.venv/bin/python -m app.cli pipeline --templates warehouse --scenes 10 --seed 7 --out /tmp/check
```

Rebuilding with the same repeat code reproduces the same tasks and fingerprint on the same platform and dependency versions.
