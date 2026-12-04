"""Frozen, versioned prompts. Identical for every model."""
from __future__ import annotations

from .catalog import PROMPT_VERSION, RULES, rule_statement

SYSTEM = (
    "You are a workplace safety inspector reviewing a single overhead image of an industrial site. "
    "Every person and object that matters carries a short ID label (W = worker, F = forklift, P = pallet or stored goods, "
    "S = spill, X = fire extinguisher, E = emergency exit). Use the scale bar to judge distances; it is marked in 1 metre steps. "
    "Answer only from what you can see in the image. Reply with a single JSON object and nothing else."
)

FORMAT = {
    "boolean": 'Return {"answer": true or false, "reason": "<one short sentence>"}.',
    "integer": 'Return {"answer": <whole number>, "reason": "<one short sentence>"}.',
    "id": 'Return {"answer": "<one ID label, for example W3 or E1>", "reason": "<one short sentence>"}.',
    "id_set": 'Return {"answer": ["<ID>", ...], "reason": "<one short sentence>"}. Use [] if none.',
    "number": 'Return {"answer": <number of metres>, "reason": "<one short sentence>"}.',
    "verdict_ids": 'Return {"answer": true or false, "ids": ["<ID>", ...], "reason": "<one short sentence>"}. Use "ids": [] when the answer is false.',
    "rule_code": 'Return {"answer": "<rule code, for example SEP-FORK>", "reason": "<one short sentence>"}.',
    "violation_set": 'Return {"answer": [["<RULE CODE>", "<ID>"], ...], "reason": "<one short sentence>"}. Use [] if there are no violations.',
}

VIEW_NOTE = {
    "camera": "The image comes from a ceiling camera looking straight down.",
    "plan": "The image is a drafted safety plan seen from above. The legend at the bottom explains every symbol.",
    "angled": "The image comes from a camera mounted high on a wall, looking down across the floor at an angle, so things further away look smaller. There is no scale bar; the joints in the concrete floor form a 6 metre grid, so use them to judge distances.",
    "photo": "The image is a photo taken at the site by its own camera or a member of staff.",
}


def rules_block(rulebook: dict, codes: list[str]) -> str:
    if not codes:
        return ""
    lines = []
    for code in codes:
        cfg = rulebook["rules"].get(code)
        if not cfg:
            continue
        lines.append(f"- {code} ({cfg['severity']}): {rule_statement(code, cfg['params'])}")
    return "Site rules:\n" + "\n".join(lines) + "\nSeverity order: critical before high before medium.\n"


PHOTO_SYSTEM = (
    "You are a workplace safety inspector reviewing a single photo taken at an industrial site. "
    "Answer only from what you can see in the photo. Reply with a single JSON object and nothing else."
)


def build(task: dict, rulebook: dict) -> dict:
    user = f"{VIEW_NOTE[task['view']]}\n{rules_block(rulebook, task.get('rules', []))}\nQuestion: {task['question']}\n{FORMAT[task['answer_type']]}"
    return {"system": PHOTO_SYSTEM if task["view"] == "photo" else SYSTEM, "user": user.strip(), "version": PROMPT_VERSION}


def build_blind(task: dict, rulebook: dict) -> dict:
    """The same question with no image, used to measure whether the image is actually needed."""
    user = ("You cannot see the image. Give your best guess anyway.\n"
            f"{rules_block(rulebook, task.get('rules', []))}\nQuestion: {task['question']}\n{FORMAT[task['answer_type']]}")
    return {"system": PHOTO_SYSTEM if task["view"] == "photo" else SYSTEM, "user": user.strip(), "version": PROMPT_VERSION + "-blind"}
