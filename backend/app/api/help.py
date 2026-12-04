"""Find my way: an in-app assistant for navigation, how-to and permission questions, answered by a Nebius AI Factory model."""
import asyncio
import re

import httpx
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from ..providers import NebiusClient
from ..services import registry as R
from .deps import PERMISSIONS, ApiError, Ctx, ctx, rate_limit

router = APIRouter(prefix="/api")

# Tried in order; the first that gives a usable answer is remembered for the rest of the process.
HELP_MODELS = ["zai-org/GLM-5.4", "MiniMaxAI/MiniMax-M3", "Qwen/Qwen3-30B-A3B-Instruct-2507", "google/gemma-3-27b-it"]
_working: dict[str, str] = {}

ROLE_NAMES = {"owner": "Owner", "engineer": "Engineer", "reviewer": "Reviewer", "viewer": "Viewer"}
PERM_TEXT = {
    "view": "see everything in the workspace and download tests and results",
    "build": "edit rulebooks, build tests, create photo tests, add photos and answers, lock tests, and start evaluations",
    "review": "confirm or flag test questions (including photo answers) and take a test as an inspector",
    "share": "create reports and share or unshare links to them",
    "models": "connect Nebius AI Factory, discover and check models, and turn models on or off",
    "admin": "invite members, change roles, remove members, rename the workspace and set the spending limit",
}

GUIDE = """
WHAT VISWISE IS
Viswise tests whether vision AI models are ready to watch workplace safety cameras (warehouses, loading docks, production floors) before a company buys or deploys one. It builds a test from the site's own safety rules, runs the candidate models on it through Nebius AI Factory, and gives a clear verdict: ready, ready with oversight, or not ready.

NAVIGATION (top bar on every page)
- [Home](/): greeting, what needs attention, workspace numbers, recent work, quick actions, and each model's latest verdict with a side-by-side chart.
- [Rulebooks](/rulebooks): site rules and acceptance targets.
- [Tests](/tests): generated tests and photo tests.
- [Models](/models): Nebius vision models and reference models.
- [Evaluations](/evaluations): runs of models on a test, and their results.
- [Reports](/reports): frozen readiness reports.
- Search (or Cmd K, Ctrl K on Windows): jump to any page, test, evaluation or report.
- Moon or sun button: switch light and dark mode.
- Avatar menu (top right): account, settings, sign out.
- Footer links: [Activity](/activity) (who changed what and when) and [Settings](/settings).
- In the demo workspace a strip under the top bar lets you view the app as Owner, Engineer, Reviewer or Viewer.

ROLES
- Owner: everything, including connecting Nebius, managing models, members, roles and the spending limit.
- Engineer: edit rulebooks, build tests, add photos and answers, run evaluations, create and share reports, review.
- Reviewer: confirm or flag questions, take the inspector test, and see everything.
- Viewer: see and download everything, change nothing.
Only an owner can change someone's role, in [Settings](/settings?tab=members).

RULEBOOKS
Start from a template (warehouse, loading dock, production floor). Open one from [Rulebooks](/rulebooks) to turn rules on or off, set severity (critical, high, medium) and limits such as the minimum distance from a moving forklift, and set the acceptance policy: the share of hazards each severity must catch, the most false alarms allowed, and how consistent a model must be. A preview draws a sample scene with violations marked. Saving creates a new version; tests keep the version they were built from.

GENERATED TESTS
[Tests](/tests) > Build a test (or [New test](/tests/new)) opens a five-step wizard: rulebook and size, views (overhead camera looking straight down, angled camera on a wall looking across the floor, or a drafted safety plan), camera conditions (clear, low light, glare, sensor noise, motion blur, haze, dirty lens, compressed video), difficulty mix, question types and twins. Viswise draws every scene, works out each right answer from the layout, and runs a quality check plus an integrity check that plants faults to prove the checker catches them. Twins are near-identical pairs: one changes just enough to flip the answer, or changes only the camera conditions so the answer must stay the same.
A test page has tabs: Overview, Tasks (browse and filter questions), Review, Set aside (flagged questions), Evaluations. Buttons: Take it as an inspector, Download, Evaluate models, Lock, Fresh scenes (a new version with new scenes), Delete.

PHOTO TESTS (your own site photos)
[Tests](/tests) > Test your own photos. Name it and pick a rulebook. Drop in JPEG, PNG or WebP photos up to 12 MB each (up to 200 per test); location and camera details are removed automatically and duplicates are refused. Click a photo to add up to 12 questions: Site rule (does anything break rule X, yes or no), Count (how many of something), or Yes or no (your own question), each with the right answer. A colleague must confirm each answer on the Confirm answers tab before it counts; the person who gave an answer cannot confirm it unless they are the only member. Flagged answers are set aside. Tabs: Photos, Confirmed, Confirm answers, Set aside, Evaluations.

REVIEWING
Open a test, then the Review tab (Confirm answers on photo tests). See the image and the right answer, then Confirm, or Flag a problem with a note, which sets the question aside so it is not scored. Locked tests cannot be reviewed.

LOCKING
A test locks automatically when its first evaluation starts (or with the Lock button) so every model is measured on exactly the same questions. A locked test gets a fingerprint and cannot be edited; build a new test or use Fresh scenes to change it.

MODELS
[Models](/models): an owner connects Nebius AI Factory once with an API key. Viswise discovers the vision models, checks each on a known image, and shows the price per 100 tasks. Models can be checked again or turned off. Reference models are always there as the floor to beat: Random guesser, Always says safe, and Text only (answers without seeing the image).

OTHER MODEL SERVICES
On [Models](/models), an owner can choose Connect a service under Other model services to add OpenAI, Anthropic, Google Gemini, Azure OpenAI, Together AI, Groq, Fireworks AI, OpenRouter, Mistral AI, Ollama on your own machine, a self-hosted server (vLLM, SGLang, TGI), or any other service that speaks the OpenAI format. Pick the service, check the address, paste the key (stored encrypted), then tick the models to add and optionally set their prices so costs and the spending limit stay right. Check each new model once. Its models then appear next to the Nebius ones when starting an evaluation. Connections can be edited or removed; models that already have results are kept but turned off.

EVALUATIONS
[Start an evaluation](/evaluations/new): pick a test, pick models, choose Think it through or Answer straight away, Steady or Varied answer style, review the cost and time estimate and the spending limit, then Start evaluation. Progress is live; you can pause, resume or stop, and finished answers are kept.
Result tabs: Readiness (verdict per model and per hazard rule, with targets), Scorecard (accuracy with ranges, hazards caught, false alarms, twin consistency, usable answers, gain from seeing), Robustness (twins and camera conditions; not shown for photo tests), Mistakes (each wrong answer on the image), Compare (head-to-head between two models), Real-world check (puts a generated test run next to a photo test run of the same models and shows whether both rank the models in the same order, how far scores differ, and which hazards the generated scenes make look easier or harder than the site photos; it needs at least two of the same models run on both), Cost and speed. Download exports results; Create report makes a report. The pencil button next to the title renames an evaluation (owners and engineers).

INSPECTOR MODE
On a test, Take it as an inspector: a person answers a sample of the same questions in the browser and gets feedback after each. Their score becomes the human bar shown next to the models.

REPORTS
From a finished evaluation choose Create report, or go to [Reports](/reports). The report opens with the Customise panel: set the title and cover details (prepared for, prepared by, site, reference), add your own fields (for example a budget code), turn sections on or off (verdicts, summary, recommendation, scorecard, charts (models side by side, hazards caught against the target, right answers by difficulty), readiness per hazard, cost and speed, examples and how many, how the test was checked, rules, notes), choose which models appear, choose and order the scorecard columns, and add a footer such as Confidential. Edit changes the title and summary text. Download gives a PDF (print or save, always in light colours), a spreadsheet (CSV) or data (JSON), all following your choices; with charts on, the downloads include the numbers behind each chart. Share creates a private link that can be turned off at any time; people with the link can download too. Owners and engineers create, customise and share reports; everyone can read and download them.

SETTINGS
[Settings](/settings): workspace name and spending limit (owner), a chart of which evaluations the money went to, [Members](/settings?tab=members) for invitations and roles (owner), [Account](/settings?tab=account) for your name, password and signed-in devices.
"""

SYSTEM = """You are "Find my way", the friendly assistant built into Viswise. You help people use the app: where things are, how to do something step by step, what a screen or result means, and what their role allows.

The person you are helping:
- Role: {role}. They can {can}.{cannot}
- Workspace: {workspace}
- Page they are on now: {page}

How to answer:
- Base every answer about Viswise on the guide below. If the guide does not cover something, say you are not sure rather than inventing a feature.
- If they ask to do something their role does not allow, say so kindly and that a workspace owner can change their role.
- Reply to greetings, thanks and small talk naturally and briefly, then offer help.
- You may explain general ideas behind the app (vision models, hazards, false alarms, why a human check matters) in plain words.
- For things unrelated to Viswise, reply in one friendly sentence that you are here to help with Viswise, and suggest something you can help with.
- Be concise: usually 1 to 4 sentences, or a short numbered list for steps. Plain, everyday words, no technical jargon. Never use em dashes.
- When you point to a page, use a link exactly as written in the guide, for example [Tests](/tests). Only use links that appear in the guide.

GUIDE
{guide}"""


class Turn(BaseModel):
    role: str = Field(pattern="^(user|assistant)$")
    text: str = Field(max_length=2000)


class HelpIn(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    page: str = Field(default="/", max_length=120)
    history: list[Turn] = Field(default_factory=list, max_length=12)


def _clean(raw: str) -> str:
    text = re.sub(r"<think>.*?</think>", "", raw or "", flags=re.S).strip()
    return text.replace(" — ", ", ").replace("—", ", ")


async def _answer(key: str, messages: list[dict]) -> str:
    client = NebiusClient(key)
    order = ([_working["model"]] if "model" in _working else []) + [m for m in HELP_MODELS if m != _working.get("model")]
    problem = "The assistant is not available right now. Please try again in a moment."
    async with httpx.AsyncClient(timeout=40) as http:
        for model in order:
            body = {"model": model, "messages": messages, "max_tokens": 700, "temperature": 0.3,
                    "chat_template_kwargs": {"enable_thinking": False, "thinking": False}}
            try:
                r = await http.post(client.base + "chat/completions", headers=client._headers(), json=body)
                text = _clean(r.json()["choices"][0]["message"].get("content") or "") if r.status_code == 200 else ""
            except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError):
                continue
            if r.status_code == 401:
                problem = "The Nebius AI Factory key was refused. An owner can update it on the Models page."
                break
            if text:
                _working["model"] = model
                return text
    raise ApiError(503, problem, "unavailable")


@router.post("/help", dependencies=[Depends(rate_limit("help", 30, 60))])
async def ask(body: HelpIn, c: Ctx = Depends(ctx)):
    key = R.get_key(c.db, c.workspace.id)
    if not key:
        raise ApiError(503, "The assistant needs a Nebius AI Factory connection. An owner can add it on the Models page.", "no_connection")
    cannot = [PERM_TEXT[p] for p in PERMISSIONS if not c.can(p)]
    system = SYSTEM.format(role=ROLE_NAMES[c.role], workspace=c.workspace.name, page=body.page, guide=GUIDE.strip(),
                           can="; ".join(PERM_TEXT[p] for p in PERMISSIONS if c.can(p)),
                           cannot=f" They cannot {'; '.join(cannot)}." if cannot else " They have full access.")
    messages = [{"role": "system", "content": system}]
    messages += [{"role": t.role, "content": t.text} for t in body.history[-10:]]
    messages.append({"role": "user", "content": body.question.strip()})
    try:
        return {"answer": await asyncio.wait_for(_answer(key, messages), 75)}
    except asyncio.TimeoutError:
        raise ApiError(504, "The assistant took too long to answer. Please try again.", "timeout")
