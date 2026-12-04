# Technical explanation

This document covers design decisions, core assumptions, reused components, model choices and the task variation strategy, then the architecture, security model and limits.

## 1. Problem and image family

Vision models are being sold to safety teams as automatic site inspectors. A buyer has no fair way to check one against *their* rules before it watches real people. Public benchmarks test generic perception, are fixed (and so leak into training data), and cannot say "this model is safe to deploy for forklift separation at 3 m".

The image family is **overhead views of industrial floors**: warehouses with racking and aisles, loading docks with staging lanes and dock doors, and production floors with machine cells and conveyors. Every scene can be drawn three ways from the same scene graph:

* **Overhead camera**: a ceiling camera looking straight down, with texture, shadows, lighting and sensor effects.
* **Angled camera**: a wall camera looking across the floor. The floor is a plane, so one projective map (a 3x3 homography, different for every scene) places every floor point exactly; far things are smaller, and people are drawn standing upright at their floor position, nearer people in front of farther ones. Measurements still come from the floor positions, so answers stay exact.
* **Safety plan**: a drafted facility plan with symbols and a legend.

People and objects that matter carry short ID labels (W worker, F forklift, P pallet, S spill, X extinguisher, E exit), and a scale bar in 1 m steps lets a model read distances (in the angled view the 6 m floor joints serve as the reference, and metric estimate questions are not asked). Labels make answers checkable without bounding-box matching and match how safety plans are annotated in practice.

## 2. Design decisions

| Decision | Why |
|---|---|
| **Procedural scenes from a scene graph** instead of photographs or image generation | Every answer must be provable. Geometry gives exact ground truth; photographs need human labels, and image generators draw things that are not in their prompt. Rendering is CPU-only and takes milliseconds, so judges can reproduce it in Docker. |
| **The customer's rulebook drives everything** | Rules are parametric (for example minimum forklift distance 1.5 to 5 m). Changing a parameter changes the scenes, the questions and the reference answers. A test measures the model against the rules the site actually enforces. |
| **Answers from geometry, never from a model** | Shapely computes distances, containment and clearances; NetworkX finds walking routes on an obstacle-aware grid. No language model is involved in creating, checking or scoring a task, so there is no circular "model grades model" step. |
| **Strict JSON answer contract** | Each question states its answer format. A tolerant parser recovers answers wrapped in prose or code fences and records whether recovery was needed; unusable replies are scored as such and counted in "usable answers". |
| **Twins** | A score on independent tasks cannot tell seeing from guessing. Twins change exactly one thing and say in advance whether the answer must change. |
| **Readiness verdict, not a leaderboard** | Buyers need a decision. Each critical or high-severity hazard is judged against a policy target using the lower bound of a 95% Wilson interval, so a lucky small sample cannot pass. |
| **Locked tests** | A test locks when its first evaluation starts. Every model measured on it sees identical tasks, and the fingerprint proves it. |
| **Modular monolith with a database job queue** | One deployable, clear seams (engine, services, API), no extra infrastructure. Workers are stateless processes that scale horizontally on Postgres. |

## 3. Core assumptions

* An overhead view is the relevant deployment geometry for floor safety cameras, and drafted plans are a realistic second depiction.
* ID labels are acceptable aids. They remove an identification step that would otherwise make answers unverifiable, while keeping every perception task (hard hats, vests, warning lights, spills, stored goods) visual.
* Rule statements in prompts are the same text a site would give an inspector. Models are told the rules, not the answers.
* A model that fails on clean synthetic scenes will not do better on messy real ones. Synthetic success is necessary, not sufficient; the report says so.
* Reference answers near a threshold are unfair to both people and models, so tasks whose deciding measurement is within a margin of a limit are removed.

## 4. Pipeline

```
rulebook ──▶ scene graph ──▶ render (camera | plan) × condition
   │             │                    │
   │             ▼                    ▼
   │       questions + answers   pixel probes, label boxes
   │             │                    │
   └──────────▶ quality gate (10 checks) ◀──┘
                     │
               integrity check (planted faults)
                     │
            eyes-needed check (text-only model)
                     │
          evaluation (Nebius AI Factory, reference models, inspector)
                     │
     scoring ▶ statistics ▶ readiness verdict ▶ report and share link
```

### 4.1 Scene generation (`engine/scene.py`)

A seeded random layout per environment places racks or machines, aisles, a vehicle lane with pedestrian crossings, walkways, exits, extinguishers, pallets, spills with or without cones, forklifts (moving with a warning light, or parked), and workers with or without hard hats and vests. A placer keeps solid objects from overlapping and keeps everything inside the floor. Difficulty bands steer clutter and the number of near misses.

### 4.2 Rules (`engine/rules.py`)

Nine rules, each with severity and parameters per rulebook:

| Code | Rule | Parameter |
|---|---|---|
| PPE-HAT | Every worker wears a hard hat | |
| PPE-VEST | Every worker wears a high-visibility vest | |
| SEP-FORK | No worker within *d* of a moving forklift | distance 1.5 to 5 m |
| LANE-PED | No pedestrians in a vehicle lane except on a crossing | |
| EXIT-CLR | Nothing stored within *c* in front of an exit | clearance 1 to 3 m |
| EXT-CLR | Nothing stored within *c* of an extinguisher | clearance 0.5 to 2 m |
| WALK-CLR | Walkways free of stored goods | |
| SPILL | Spills cordoned with warning cones | |
| EGRESS | Every worker within *m* walking metres of an exit | max distance 15 to 40 m |

`rules.evaluate` returns every violation with the people and objects involved and the measurements behind it. `margin_problems` reports measurements too close to a limit.

### 4.3 Rendering (`engine/render.py`)

NumPy and Pillow draw both depictions at 1280 px wide with bundled fonts, so output is byte-identical for a given seed and dependency set. Camera conditions: clear, low light, glare, sensor noise, motion blur, haze (a veil that thickens with distance in the angled view), dirty lens (soft smudges and dust specks) and compressed video (reduced resolution with heavy JPEG blocking, like a busy network stream). Each is seeded, so it is reproduced exactly. The renderer also returns each label's box and anchor, and pixel probes (for example the colour at a worker's helmet and vest) used by the render gate. In the angled view a probe must find the expected colour itself, so a person hidden behind a nearer person fails the gate and that image's tasks are set aside rather than scored.

### 4.4 Questions (`engine/questions.py`)

| Category | Skill | Example |
|---|---|---|
| Spot the hazard | Perception | Is anything stored on a green pedestrian walkway? |
| Counting | Perception | How many forklifts are moving? |
| Protective equipment | Perception | Which workers are missing a hard hat, a vest, or both? |
| Who is closest | Spatial reasoning | Which worker is closest to forklift F3? |
| Measure with the scale bar | Spatial reasoning | Distance in metres from W1 to X2 |
| Walking route | Spatial reasoning | Which exit can W7 reach by the shortest walking route? |
| Apply a site rule | Rule application | Is SEP-FORK broken? If so, by whom? |
| What to fix first | Rule application | Which broken rule is most serious? |
| Full inspection | Rule application | List every violation as rule and ID pairs |

Every task carries evidence (highlights, circles, lines, routes, zones) drawn over the image in the product, a difficulty score from named factors (question type, clutter, camera condition, how close the call is, people involved, trap answers, view) and a band (easy, medium, hard, expert).

**Walking-route traps**: route questions are preferred where the nearest exit in a straight line is not the nearest on foot. Choosing the straight-line exit is labelled "cut through obstacles".

### 4.5 Quality gate (`engine/validate.py`)

Per task: scene integrity, image matches the scene (re-render and compare hash, pixel probes), labels readable (inside the image, not covered), answer re-derived independently from the scene, no knife-edge cases, no duplicates. Per test: balanced yes and no answers, twins behave (threshold twins flip, others hold), difficulty mix close to the request. Optional: needs the image (a text-only model answers without the image; tasks it gets right by chance are removed). A twin is usable only if its partner passed.

### 4.6 Integrity check

Before a test is used, 36 valid tasks are copied and broken in six ways: reference answer changed, object moved without redrawing, image file damaged, task copied twice, worker placed exactly on a limit, question naming an object that does not exist. Every broken copy must be caught by the gate. Results are stored on the test and shown in the product and the report. This is mutation testing of the checker itself.

### 4.6a Photo tests (`api/photos.py`)

A photo test holds a team's own site photos instead of generated scenes. Each upload is size-capped while streaming, opened and verified with Pillow, turned upright from its orientation tag, scaled to at most 1600 px on the longest side and re-encoded as JPEG, which drops all EXIF data including GPS. Identical photos are refused. Each photo takes up to 12 questions of three kinds: a site rule (yes or no, scored as a hazard for that rule so it feeds catch rate, false alarms and the verdict), a count, or a custom yes or no question. Answers start as waiting; they become valid only when a second member of the workspace confirms them (the person who gave the answer cannot, unless they are the only member). Only valid tasks are evaluated. Locking seals the test with a SHA-256 fingerprint over each photo hash, question and answer. Generator-only measures (twins, conditions, difficulty, gain from seeing) do not apply and are not shown for photo tests.

### 4.7 Scoring and statistics (`engine/scoring.py`, `engine/stats.py`, `services/analytics.py`)

* Exact match for yes or no, IDs and counts; tolerance bands for measurement (partial credit outside it); set F1 for full inspections.
* Failure labels: missed hazard, false alarm, wrong person or object, miscount, measurement error, cut through obstacles, invented object, unusable answer, declined, no response, incomplete inspection, wrong priority.
* Per model: accuracy with Wilson 95% interval; hazard catch rate and false alarms per rule; by question type, skill, difficulty, view, condition, environment; twin consistency per kind; route traps; measurement error; usable answers; latency p50 and p95; tokens; cost; cost per right answer; gain from seeing (model accuracy minus the text-only model's).
* Head to head: exact McNemar test on tasks where two models disagree.
* Readiness: each enabled critical or high rule is **ready** when the lower bound of its 95% catch-rate interval meets the target, **ready with oversight** when the catch rate is within the oversight margin, otherwise **not ready**; plus checks on false alarms, twin consistency and usable answers. Any not ready means the model is not ready.

## 5. Task variation strategy

Variation is structural, not cosmetic:

1. **Rulebook**: three templates with different rules, severities and parameters. Changing a parameter changes which scenes contain violations and every affected answer.
2. **Environment**: warehouse, loading dock and production floor have different layouts and objects.
3. **Depiction**: overhead camera, angled camera or safety plan.
4. **Condition**: clear, low light, glare, sensor noise, motion blur, haze, dirty lens, compressed video.
5. **Question type**: nine categories across three skills and eight answer formats.
6. **Difficulty**: requested mix across four bands, steered by clutter, near misses and traps. For each scene the generator drafts one question of every type and keeps those whose difficulty score falls closest to the band the scene was asked for; the angled view counts as harder and takes fewer harsh conditions in easier bands.
7. **Twins**: threshold (answer must flip), condition and depiction (answer must hold).
8. **Seed**: a repeat code reproduces a test exactly; "fresh scenes" builds the same recipe with new scenes, so a model cannot memorise a test.

Deduplication removes tasks with the same question on the same image.

## 6. Model choices

* **Models under test**: any vision model on **Nebius AI Factory**. The Models page and the CLI discover the catalogue (`GET /v1/models?verbose=true`), classify vision models by name and metadata, and run a connection check that asks the model to count workers in a known scene. Each model is called through the OpenAI-compatible chat API with the image as base64, the same frozen prompt (version `p3`) and temperature 0 by default.
* **Text-only model** (also on Nebius AI Factory): answers every task without the image for the "needs the image" check and the gain from seeing. A strong instruction-tuned model is chosen automatically from a preference list.
* **Reference models**, built in and free: random guesser (uniform over the valid answer space), always says safe (the trivial "no hazard" policy), and text only. They set the floor a useful model must clear and prove the metrics separate guessing from seeing.
* **Inspector**: people, through inspector mode.
* No model is used for generation, ground truth, validation, scoring or report text. Report summaries are written from computed numbers by a template.

## 7. Reused components

FastAPI, Pydantic, SQLAlchemy, Uvicorn, httpx, cryptography (Fernet), NumPy, Pillow, Shapely, NetworkX, psycopg and pytest on the server; React 18, React Router 6, Recharts, lucide-react and Vite in the web app. Fonts: Inter, Hedvig Letters Serif and JetBrains Mono (SIL Open Font License). Everything else (generator, renderer, rules, questions, validation, integrity check, scoring, statistics, readiness, job queue, auth, interface) is written for this project.

## 8. Architecture

```
browser ─▶ FastAPI (auth, RBAC, CSRF, rate limits, security headers, SPA)
              │
              ├── services: suites, evaluations, analytics, registry, audit, jobs
              │        │
              │        └── engine (pure Python, no web or database code)
              │
              ├── database: SQLite (WAL) or Postgres
              └── blob store: content-addressed images on disk
workers (embedded threads or `python -m app.worker`, any number)
              └── claim jobs atomically, heartbeat, retry with backoff
Nebius AI Factory ◀── bounded concurrency, retries on 429 and 5xx, timeouts
```

* **Jobs**: a `jobs` table with atomic claim, heartbeats, recovery of jobs whose worker died (3 minutes without a heartbeat), retries with backoff, and cancellation. Postgres schema creation is guarded by an advisory lock so many processes can start together.
* **Evaluations**: batched, concurrent model calls; every answer is stored with an idempotency key over evaluation, model, task, prompt version and settings, so retries and resumes never pay twice; pause, resume and stop at any time; the spending limit is checked before starting and before each batch, and the run pauses itself instead of overspending.
* **Images**: stored once by SHA-256, served only to members of the owning workspace (or through an active share token), with cached thumbnails.
* **Reproducibility**: seed, generator version, rulebook snapshot, prompt version and settings are stored with every test and run. The test fingerprint is a hash over its ordered tasks and images; rebuilding with the same repeat code gives the same fingerprint (tested).
* **Scaling**: the web tier is stateless apart from an in-process rate limiter (swap for a shared store when running several replicas). Workers scale out (`docker compose up --scale worker=8`). Test size is capped per build (`VISWISE_MAX_SUITE_SCENES`, default 200).

## 9. Security and access

| Area | Control |
|---|---|
| Passwords | scrypt hashing; at least 10 characters with a letter and a number |
| Sessions | random tokens stored as HMAC hashes, httpOnly SameSite=Lax cookie (Secure behind HTTPS), 14-day expiry, listed and revocable per device, all other sessions revoked on password change |
| Login abuse | per-IP rate limits on sign-up, sign-in and demo; account lockout after 6 failures for 10 minutes; one generic error for wrong email or password |
| CSRF | every state-changing API request must carry the `x-viswise` header, which a cross-site form cannot send |
| Roles | checked on the server on every route; the interface mirrors them |
| Isolation | every query is scoped to the caller's workspace; IDs from other workspaces return 404 |
| Secrets | Nebius and other service keys encrypted with Fernet at rest, never returned to the browser (only the last four characters) |
| Other services | owners only; http(s) addresses only; link-local, metadata, multicast and reserved addresses refused; private and local networks allowed for self-hosted models unless `VISWISE_ALLOW_PRIVATE_ENDPOINTS=false`; no redirects followed |
| Headers | strict Content-Security-Policy (self only, no inline scripts), nosniff, frame denial, referrer policy, no-store on API responses, 2 MB request limit (13 MB for photo uploads) |
| Sharing | report links are random tokens stored hashed, shown once, revocable |
| Audit | every significant change is written to the activity log with who and when |

Roles:

| Capability | Owner | Engineer | Reviewer | Viewer |
|---|---|---|---|---|
| See everything in the workspace, download tests and results | yes | yes | yes | yes |
| Edit rulebooks, build and lock tests, upload photos and give answers, run evaluations | yes | yes | | |
| Review tasks and confirm photo answers, take the inspector test | yes | yes | yes | |
| Create reports and share links | yes | yes | | |
| Connect Nebius AI Factory, manage models | yes | | | |
| Members, roles, invitations, workspace and spending limit | yes | | | |

## 10. What we do not claim

* Results on synthetic scenes do not certify a model for a real site. They show where it fails under controlled, provable conditions, which is the evidence a buyer needs before a site trial. The **Real-world check** tab measures how far to trust them for a given site: it compares a generated run and a photo run of the same models (pairs of models in the same order, Kendall rank agreement, average score shift, and hazards the generated scenes make look easier or harder), and marks the result as early evidence when the photo test has fewer than 30 checked questions.
* Measured catch rates come with intervals. Rules with fewer than eight hazards in a test are marked "few examples".
* Rendering is deterministic for a fixed dependency set; another platform may produce different bytes, and so a different fingerprint, for the same seed. Within one environment rebuilds are exact.
