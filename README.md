<p align="center"><img src="docs/logo-readme.png" alt="Viswise" width="420" /></p>

<h3 align="center">Acceptance testing for workplace safety vision AI</h3>

<p align="center">
Turn your own safety rulebook into fresh, provably correct inspection scenes, test vision models on them,<br/>
and get a readiness verdict for every hazard, with evidence anyone can check on the image.
</p>

---

## Contents

1. [Problem statement](#problem-statement)
2. [What Viswise does](#what-viswise-does)
3. [How it works](#how-it-works)
4. [Features](#features)
5. [Findings](#findings)
6. [Why the results can be trusted](#why-the-results-can-be-trusted)
7. [Tech stack](#tech-stack)
8. [Getting started](#getting-started)
9. [Running the pipeline from the command line](#running-the-pipeline-from-the-command-line)
10. [Configuration](#configuration)
11. [Tests](#tests)
12. [Project structure](#project-structure)
13. [Limitations and next steps](#limitations-and-next-steps)
14. [Further documentation](#further-documentation)

---

## Problem statement

**Can vision AI be trusted to spot workplace hazards?**

Workplace accidents and work-related illness kill nearly 3 million people every year (International Labour Organization, 2023). In the United States alone, forklift incidents killed 614 workers between 2011 and 2017 (US Bureau of Labor Statistics). Camera-based AI is increasingly sold as a way to catch these hazards early, but a safety manager has no easy way to check a vendor's claim before the system goes live.

Existing model tests do not answer that question well:

* They are **fixed and public**, so models can be tuned to them and scores stop meaning much.
* They **do not follow your site's rules**: your forklift distance, your protective equipment, your exits.
* Their **answers are labelled by hand**, so nobody can prove a label is right.
* They give a **single score**, when a safety team needs to know which hazards a model can and cannot be trusted with.

## What Viswise does

Viswise is acceptance testing for safety vision AI. A safety team describes its site rules once. Viswise then:

1. **Builds fresh test scenes from those rules**, every time, in three camera views and eight camera conditions.
2. **Works out every right answer from the scene's geometry**, so each answer can be proven and is shown on the image.
3. **Checks its own tests before any model sees them**, and plants faults on purpose to prove the checks work.
4. **Runs vision models** through Nebius AI Factory or any other OpenAI-compatible service, with the cost shown up front.
5. **Returns a verdict per hazard**: *ready*, *ready with oversight* (a person checks the alerts) or *not ready*, measured against the targets the team set.
6. **Produces a frozen report** that can be shared with a private link and downloaded as PDF, CSV or JSON.

No model is used to create scenes, answers, checks or scores. Those come from deterministic code, so the same settings always give the same test, byte for byte.

## How it works

```
Rulebook ─► Scene graphs ─► Rendered images ─► Questions with proven answers
                                                          │
          ┌───────────────────────────────────────────────┘
          ▼
   Quality gate (every task) ─► Integrity check (planted faults) ─► Text-only check
                                                                          │
          ┌───────────────────────────────────────────────────────────────┘
          ▼
   Model evaluation ─► Scoring ─► Statistics (95% ranges) ─► Verdict per hazard ─► Report
```

| Stage | What happens |
|---|---|
| **Rulebook** | Site rules with a severity and parameters (for example, the minimum distance between a worker and a moving forklift), plus targets: the share of critical and high hazards a model must catch, the most false alarms allowed, the consistency required across twins. |
| **Scenes** | A scene graph places racks, lanes, exits, extinguishers, spills, forklifts and workers with their equipment. It is drawn from overhead, from an angled wall camera or as a safety plan, under clear light, low light, glare, noise, blur, haze, a dirty lens or heavy compression. |
| **Questions** | Nine kinds: spot the hazard, apply a site rule, protective equipment, counting, who is closest, measuring with the scale bar, walking route to an exit, what to fix first and full inspection. The right answer is computed from the scene, never written by hand. |
| **Twins** | Pairs of scenes that differ in one controlled way. A threshold twin moves a worker across a rule's limit, so the answer must change. A depiction or condition twin only changes the view or the camera, so the answer must stay the same. |
| **Quality gate** | Ten checks: valid scene, image matches the scene, labels readable, answer worked out a second time, no answer sitting on a rule's limit, no duplicates, balanced answers, twins that behave, the requested difficulty mix, and needs the image (the text-only check below). Failing tasks are set aside with the reason shown. |
| **Integrity check** | Before a test is used, Viswise copies valid tasks, breaks each copy in one of six ways and confirms the quality gate catches every one. |
| **Text-only check** | A text-only model answers every question without the image. Tasks it gets right without looking are set aside (except yes or no questions, where a lucky guess proves little). |
| **Evaluation** | Each model answers every task. Answers are parsed, scored against the proven answer and labelled with the kind of mistake. |
| **Verdict** | Each critical or high-severity hazard is measured against its target using the lower bound of a 95% Wilson interval, so a lucky run cannot pass. Hazards with too few examples are marked as such. |

## Features

**Rulebooks**
* Templates for a warehouse, a loading dock and a production floor.
* Switch rules on or off, set severity and tune parameters with a live sample scene that marks the problems.
* Versioned, so every test records exactly which rules it used.

**Tests**
* A five-step wizard: scenes, views, camera conditions, difficulty mix, question types and twins.
* Repeat codes: the same settings and code always build the identical test.
* Reviewers can confirm or flag tasks. A test locks when its first evaluation starts, so every model is measured on the same thing.

**Site photos**
* Upload JPEG, PNG or WebP photos. Location and camera data are removed on upload.
* Ask each photo a question with its right answer. A second person must confirm every answer before it counts.
* A real-world check compares how models rank on generated scenes with how they rank on your photos.

**Models**
* Connect Nebius AI Factory once. Viswise finds the vision models available, checks each on a known image and shows the price per 100 tasks.
* Connect any other OpenAI-compatible service as well: OpenAI, Anthropic, Google Gemini, Azure OpenAI, Together, Groq, Fireworks, OpenRouter, Mistral, Ollama, or a self-hosted vLLM, SGLang or TGI server.
* Reference models (random guesser, always says safe, text only) are always included as the floor any useful model must clear.
* API keys are encrypted at rest and never shown again.

**Evaluations**
* Cost and time estimate before starting. A spending limit is enforced during the run.
* Live progress with pause, resume and stop. Jobs survive a restart.
* Results: readiness per hazard, a scorecard with 95% ranges, skill by difficulty, robustness across camera conditions and twins, a mistake explorer that opens each failure on the image with the evidence drawn, head-to-head comparisons with significance tests, and cost per hazard caught.

**Inspector mode**
* A person takes a sample of the same tasks in the browser. Their score becomes the human bar shown next to the models.

**Reports and sharing**
* A frozen readiness report with a private share link that can be turned off at any time.
* Customise the cover, sections, models, scorecard columns, your own fields and the footer. Downloads as PDF, CSV and JSON follow those choices.

**Teams and roles**
* Four roles: owner, engineer, reviewer and viewer, enforced on the server for every request.
* Invitations, an activity log, a built-in help assistant, and light and dark themes.

## Findings

Results from evaluations run on Nebius AI Factory in December 2026.

**Warehouse test, 175 checked tasks**

| Model | Right answers | Verdict |
|---|---|---|
| Inkling 2 Small | 77% | Not ready |
| MiniMax M3.1 Flash | 74% | Not ready |
| Qwen3.8 27B | 71% | Not ready |
| Text-only model (reference, no image) | 34% | Not ready |
| Always says safe (reference) | 30% | Not ready |
| Random guesser (reference) | 21% | Not ready |

What the numbers show:

* **None of the models is ready.** All three caught only 33% to 50% of blocked emergency exits, against a target of 90%.
* **Full inspections are hard.** Asked to list every problem in one scene, the models were right 0% to 14% of the time.
* **The models do use the image.** They scored 37 to 43 points higher than a text-only model answering the same questions blind.
* **Camera angle matters.** On a loading dock test (90 tasks), GLM 5.3 Flash scored 64% from overhead and 53% on the angled wall camera, 11 points lower.
* **Price is not quality.** MiniMax M3.1 Flash got 74% right for $0.30. Qwen3.8 27B got 71% for $1.69 on the same 175 tasks.

The [`samples/`](samples/README.md) folder holds three complete tests (warehouse, loading dock and production floor) with every image, task, answer, metric and a readable `FINDINGS.md` for each. They are evaluated with the reference models, so they can be reproduced offline with no API key.

## Why the results can be trusted

| Check | Result |
|---|---|
| Quality gate on the three sample tests | 516 of 516 tasks passed |
| Integrity check (planted faults) | 108 of 108 caught, 36 of 36 on each test |
| Scorer given the right answers | Every task scored right |
| Scorer given wrong answers | Every task marked wrong |
| Repeatability | Two runs with the same repeat code give byte-identical images |
| Automated tests | 48 passing (engine, scoring, statistics, roles, security, photos, reports) |
| Multi-worker deployment | Validated on Postgres with two workers |

Logs are in [`samples/validation/`](samples/validation/) and the full evidence is in [`docs/VALIDATION.md`](docs/VALIDATION.md).

## Tech stack

| Layer | Technology |
|---|---|
| Web app | React 18, React Router, Recharts, lucide-react, built with Vite |
| API and server | Python 3.12, FastAPI, Uvicorn, Pydantic, SQLAlchemy 2 |
| Job queue | Durable database-backed queue with pause, resume and crash recovery; runs inside the web process or as separate workers |
| Database | SQLite on a laptop, PostgreSQL (psycopg 3) for a team |
| Scene engine | NumPy, Shapely (geometry), NetworkX (walking routes), Pillow (rendering) |
| Model access | Nebius AI Factory through its OpenAI-compatible API, plus any other OpenAI-compatible service, via httpx |
| Security | Encrypted stored keys (cryptography), signed sessions, role checks on every request, private network guard for model endpoints |
| Testing | pytest |
| Deployment | Docker and Docker Compose (web app, two workers and Postgres) |
| Fonts | Inter, Hedvig Letters Serif, JetBrains Mono (SIL Open Font License) |

```
┌──────────────┐      ┌───────────────────────────────────────────┐      ┌──────────────────────┐
│   Web app    │ ───► │              Viswise server               │ ───► │  Nebius AI Factory   │
│ React, Vite  │      │  API and job queue (FastAPI)              │      │  (or any OpenAI-     │
└──────────────┘      │  Scene engine (NumPy, Shapely, NetworkX,  │      │  compatible service) │
                      │  Pillow)                                  │      │  Vision models answer│
                      │  Quality gate and scorer                  │      │  the test questions  │
                      │  Database (SQLite or Postgres)            │      └──────────────────────┘
                      └───────────────────────────────────────────┘
```

## Getting started

### Prerequisites

Choose one:

* **Docker** with Docker Compose, or
* **Python 3.12**, **Node.js 20 or newer** and **pnpm** (`corepack enable` installs it).

A Nebius AI Factory API key is optional. Without one, the app, the demo workspace, the tests and the pipeline all work with the reference models.

### 1. Get the code

```bash
git clone https://github.com/likhitha-km/viswise.git
cd viswise
cp .env.example .env        # optional: add VISWISE_NEBIUS_API_KEY to reach real vision models
```

### 2a. Run with Docker (recommended)

```bash
docker compose up --build
```

This starts the web app, two background workers and Postgres. Open **http://localhost:8000** and choose **Open the demo** on the sign-in page to explore a ready-made workspace, or create your own account.

Stop it with `Ctrl+C`, or run `docker compose down`.

### 2b. Run locally

```bash
make setup                  # creates .venv with Python 3.12, installs Python and web dependencies
make run                    # builds the web app and serves everything on http://localhost:8000
```

If your Python 3.12 has a different name, pass it in: `make setup PYTHON=/path/to/python3.12`.

For development with hot reload:

```bash
make dev                    # API on http://localhost:8000, web app on http://localhost:5173
```

<details>
<summary>Without make</summary>

```bash
python3.12 -m venv .venv
.venv/bin/pip install -r backend/requirements-dev.txt
cd frontend && pnpm install --frozen-lockfile && pnpm build && cd ..
cd backend && PYTHONPATH=. ../.venv/bin/python -m uvicorn app.main:app --port 8000
```
</details>

### 3. Use it

1. Open **http://localhost:8000** and choose **Open the demo**, or sign up.
2. Go to **Models** and paste your Nebius AI Factory key (or rely on the one in `.env`). Viswise lists the available vision models and checks each one.
3. Open **Rulebooks**, pick a template and adjust the rules and targets.
4. Choose **New test**, follow the five steps and wait for the quality and integrity checks.
5. Open the test, choose **Evaluate models**, pick models, review the cost estimate and start.
6. Read the results, open mistakes on the image, then create and share a report.

Local data (database, images, the generated session secret) is kept in `data/`, which is never committed.

## Running the pipeline from the command line

The whole flow also runs headless, end to end: build tests, run the checks, evaluate models and write the findings.

```bash
make pipeline               # reference models only, no API key needed
make pipeline-live          # also evaluates up to 3 vision models on Nebius AI Factory
```

or directly:

```bash
cd backend
PYTHONPATH=. ../.venv/bin/python -m app.cli pipeline \
  --templates warehouse dock production \
  --scenes 30 \
  --seed 20261203 \
  --out ../samples
```

| Option | Default | Meaning |
|---|---|---|
| `--templates` | all three | Which rulebook templates to build tests from: `warehouse`, `dock`, `production` |
| `--scenes` | 30 | Scenes per test |
| `--seed` | 20261203 | Repeat code. The same code and settings always build the identical test |
| `--out` | | Folder for the outputs |
| `--live` | off | Also evaluate vision models on Nebius AI Factory (needs `VISWISE_NEBIUS_API_KEY`) |
| `--max-models` | | How many live vision models to evaluate |
| `--concurrency` | | Parallel model requests |
| `--spend-limit` | 25.0 | Spending limit in US dollars for live runs |
| `--work` | temporary | Keep the working database in this folder |

Each test folder contains `test/tasks.jsonl`, `test/images/`, `test/scenes.json`, `test/quality.json`, `results.csv`, `results.json`, `summary.json`, `report.json` and `FINDINGS.md`.

With Docker:

```bash
docker compose run --rm pipeline       # writes ./samples
```

## Configuration

All settings are optional and read from environment variables or `.env`. See [`.env.example`](.env.example).

| Variable | Default | Purpose |
|---|---|---|
| `VISWISE_NEBIUS_API_KEY` | empty | Nebius AI Factory key for the pipeline and the demo workspace. Each workspace can also store its own key from the Models page |
| `VISWISE_NEBIUS_BASE_URL` | `https://api.tokenfactory.nebius.com/v1/` | Nebius API address |
| `VISWISE_DATABASE_URL` | SQLite in `data/` | For example `postgresql+psycopg://user:pass@host:5432/viswise` |
| `VISWISE_DATA_DIR` | `data/` | Where images and uploads are stored |
| `VISWISE_SECRET_KEY` | generated | Signs sessions and encrypts stored keys. Generated into `data/.secret_key` when empty |
| `VISWISE_COOKIE_SECURE` | `false` | Set to `true` behind HTTPS |
| `VISWISE_PUBLIC_BASE_URL` | `http://localhost:8000` | Used in share links |
| `VISWISE_EMBEDDED_WORKER` | `true` | Run jobs inside the web process. Set to `false` and run `python -m app.worker` for separate workers |
| `VISWISE_WORKER_CONCURRENCY` | `6` | Parallel jobs per worker |
| `VISWISE_DEMO_SEED` | `true` | Create the demo workspace on first start |
| `VISWISE_DEMO_LIVE` | `false` | Add live Nebius models to the demo's first evaluation |
| `VISWISE_ALLOW_PRIVATE_ENDPOINTS` | `true` | Allow connecting models on a local or private network (Ollama, vLLM). Set to `false` on a public server |

## Tests

```bash
make test                   # 48 tests
make validate               # tests and the pipeline, with logs written to samples/validation/
docker compose run --rm tests
```

The tests cover scene generation, rendering, answer checking, the quality gate and integrity check, scoring and answer parsing, statistics, twins, repeatability, every role permission, workspace isolation, request security, password rules, photo tests, reports and downloads.

## Project structure

```
backend/
  app/
    engine/        scene generator, renderer, rules, questions, twins, validation, scoring, statistics (no web code)
    services/      job queue, test building, evaluations, analytics, model registry, audit log
    api/           HTTP API: sign-in and roles, workspace and models, rulebooks and tests, photos, evaluations, other model services, reports, help
    core/          settings, database, security, storage
    cli.py         headless pipeline
    worker.py      background worker
    main.py        application entry point
  tests/           engine and API tests
frontend/
  src/             React pages and components
  public/          fonts, logos and images
samples/           three generated tests with results and findings, plus validation logs
docs/              technical design and validation evidence
scripts/           helper that renders the scene images used on the landing page
Dockerfile
docker-compose.yml
Makefile
```

## Limitations and next steps

* **Drawn scenes and a small photo set.** The generated scenes are drawn, not filmed, and our own photo test currently has only a few confirmed answers; the real-world check needs at least 10 before it gives a verdict. *Next step:* add a few dozen confirmed photos from a real site. Upload, privacy clean-up and a second person's confirmation are already built in.
* **Rare hazards have wide ranges.** Some hazards appear only a few times in one test, so the likely range around their score is wide. These are marked "Few examples" on every result. *Next step:* build a larger test, or one focused on that hazard.

## Further documentation

* [`docs/TECHNICAL.md`](docs/TECHNICAL.md): design decisions, assumptions, model choices, variation strategy, architecture and security.
* [`docs/VALIDATION.md`](docs/VALIDATION.md): quality gate and integrity results, test logs, failure cases and fixes.
* [`samples/README.md`](samples/README.md): sample outputs and findings.
