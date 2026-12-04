"""Static catalogs: rules, rulebook templates, environments, conditions, question categories.

Everything a person sees is phrased in plain language here, so the API and the
interface never have to invent wording.
"""
from __future__ import annotations

import copy

GENERATOR_VERSION = "1.5.0"
PROMPT_VERSION = "p3"

SEVERITY_RANK = {"critical": 3, "high": 2, "medium": 1}

# --------------------------------------------------------------------------------------
# Rules
# --------------------------------------------------------------------------------------
RULES: dict[str, dict] = {
    "PPE-HAT": {
        "code": "PPE-HAT",
        "name": "Hard hats on the floor",
        "statement": "Every worker on the floor must wear a hard hat.",
        "hazard": "Head protection",
        "params": {},
        "default_severity": "critical",
        "subject": "worker",
    },
    "PPE-VEST": {
        "code": "PPE-VEST",
        "name": "High-visibility vests",
        "statement": "Every worker on the floor must wear a high-visibility vest.",
        "hazard": "Visibility",
        "params": {},
        "default_severity": "high",
        "subject": "worker",
    },
    "SEP-FORK": {
        "code": "SEP-FORK",
        "name": "Forklift separation",
        "statement": "No worker may be within {distance} m of a moving forklift. Moving forklifts project a blue warning light on the floor in front of them.",
        "hazard": "Struck by vehicle",
        "params": {"distance": {"label": "Minimum distance", "unit": "m", "default": 3.0, "min": 1.5, "max": 5.0, "step": 0.5}},
        "default_severity": "critical",
        "subject": "worker",
    },
    "LANE-PED": {
        "code": "LANE-PED",
        "name": "Stay out of vehicle lanes",
        "statement": "Workers on foot must not stand in a vehicle lane (the area between the solid yellow lines) except on a striped crossing.",
        "hazard": "Struck by vehicle",
        "params": {},
        "default_severity": "high",
        "subject": "worker",
    },
    "EXIT-CLR": {
        "code": "EXIT-CLR",
        "name": "Clear emergency exits",
        "statement": "Nothing may be stored within {clearance} m in front of an emergency exit.",
        "hazard": "Blocked escape",
        "params": {"clearance": {"label": "Clear space in front", "unit": "m", "default": 1.5, "min": 1.0, "max": 3.0, "step": 0.5}},
        "default_severity": "critical",
        "subject": "exit",
    },
    "EXT-CLR": {
        "code": "EXT-CLR",
        "name": "Accessible extinguishers",
        "statement": "Nothing may be stored within {clearance} m of a fire extinguisher.",
        "hazard": "Fire response",
        "params": {"clearance": {"label": "Clear space around", "unit": "m", "default": 1.0, "min": 0.5, "max": 2.0, "step": 0.25}},
        "default_severity": "medium",
        "subject": "extinguisher",
    },
    "WALK-CLR": {
        "code": "WALK-CLR",
        "name": "Clear walkways",
        "statement": "Green pedestrian walkways must be free of pallets and stored goods.",
        "hazard": "Trips and blocked routes",
        "params": {},
        "default_severity": "medium",
        "subject": "pallet",
    },
    "SPILL": {
        "code": "SPILL",
        "name": "Cordoned spills",
        "statement": "Any liquid spill on the floor must be surrounded by warning cones.",
        "hazard": "Slips",
        "params": {},
        "default_severity": "high",
        "subject": "spill",
    },
    "EGRESS": {
        "code": "EGRESS",
        "name": "Walking distance to an exit",
        "statement": "Every worker must be able to reach an emergency exit within {max_distance} m of walking (around racks and machines, not through them).",
        "hazard": "Escape time",
        "params": {"max_distance": {"label": "Maximum walking distance", "unit": "m", "default": 24.0, "min": 15.0, "max": 40.0, "step": 1.0}},
        "default_severity": "high",
        "subject": "worker",
    },
}

RULE_ORDER = list(RULES.keys())


def rule_statement(code: str, params: dict) -> str:
    spec = RULES[code]
    values = {k: _fmt(params.get(k, v["default"])) for k, v in spec["params"].items()}
    return spec["statement"].format(**values)


def _fmt(v: float) -> str:
    return f"{v:g}"


def default_rule_config(code: str, enabled: bool = True) -> dict:
    spec = RULES[code]
    return {
        "enabled": enabled,
        "severity": spec["default_severity"],
        "params": {k: v["default"] for k, v in spec["params"].items()},
    }


DEFAULT_POLICY = {
    "critical_min_recall": 0.90,
    "high_min_recall": 0.80,
    "max_false_alarm_rate": 0.15,
    "min_twin_consistency": 0.80,
    "min_format_reliability": 0.95,
    "oversight_margin": 0.15,
}

POLICY_FIELDS = {
    "critical_min_recall": {"label": "Critical hazards caught", "help": "Share of critical hazards the model must catch.", "unit": "%"},
    "high_min_recall": {"label": "High hazards caught", "help": "Share of high-severity hazards the model must catch.", "unit": "%"},
    "max_false_alarm_rate": {"label": "False alarms allowed", "help": "Largest share of safe situations the model may wrongly flag.", "unit": "%"},
    "min_twin_consistency": {"label": "Consistency across twins", "help": "How often the model must stay right when a scene is changed in a controlled way.", "unit": "%"},
    "min_format_reliability": {"label": "Usable answers", "help": "Share of answers that must be complete and readable.", "unit": "%"},
    "oversight_margin": {"label": "Oversight band", "help": "How far below a target a model may fall and still be usable with a person checking its work.", "unit": "%"},
}


def _rules(enabled: list[str], overrides: dict | None = None) -> dict:
    out = {c: default_rule_config(c, c in enabled) for c in RULE_ORDER}
    for code, patch in (overrides or {}).items():
        out[code].update({k: v for k, v in patch.items() if k != "params"})
        out[code]["params"].update(patch.get("params", {}))
    return out


TEMPLATES = {
    "warehouse": {
        "key": "warehouse",
        "name": "Warehouse standard",
        "description": "Racked storage with forklift traffic, pedestrian walkways and emergency exits.",
        "environments": ["warehouse"],
        "rules": _rules(RULE_ORDER),
    },
    "dock": {
        "key": "dock",
        "name": "Loading dock",
        "description": "Staging lanes and dock doors with heavy vehicle movement. Tighter forklift separation.",
        "environments": ["dock"],
        "rules": _rules(RULE_ORDER, {"SEP-FORK": {"params": {"distance": 3.5}}, "EXT-CLR": {"severity": "high"}}),
    },
    "production": {
        "key": "production",
        "name": "Production floor",
        "description": "Machine cells and conveyors with walkways. Spill control is critical.",
        "environments": ["production"],
        "rules": _rules(RULE_ORDER, {"SPILL": {"severity": "critical"}, "EGRESS": {"params": {"max_distance": 22.0}}}),
    },
}


def template_copy(key: str) -> dict:
    return copy.deepcopy(TEMPLATES[key])


# --------------------------------------------------------------------------------------
# Environments, depictions and conditions
# --------------------------------------------------------------------------------------
ENVIRONMENTS = {
    "warehouse": {"key": "warehouse", "name": "Warehouse aisles", "camera": "AISLE"},
    "dock": {"key": "dock", "name": "Loading dock", "camera": "DOCK"},
    "production": {"key": "production", "name": "Production floor", "camera": "LINE"},
}

VIEWS = {
    "camera": {"key": "camera", "name": "Overhead camera", "description": "What a ceiling camera sees."},
    "plan": {"key": "plan", "name": "Safety plan", "description": "A drafted facility plan with a legend."},
    "angled": {"key": "angled", "name": "Angled camera", "description": "A wall camera looking across the floor. People stand upright and far things look smaller."},
}
CAMERA_VIEWS = ("camera", "angled")

CONDITIONS = {
    "clear": {"key": "clear", "name": "Clear", "severity": 0.0},
    "low_light": {"key": "low_light", "name": "Low light", "severity": 0.6},
    "glare": {"key": "glare", "name": "Glare", "severity": 0.45},
    "noise": {"key": "noise", "name": "Sensor noise", "severity": 0.5},
    "blur": {"key": "blur", "name": "Motion blur", "severity": 0.55},
    "haze": {"key": "haze", "name": "Haze", "severity": 0.45},
    "dirty_lens": {"key": "dirty_lens", "name": "Dirty lens", "severity": 0.5},
    "compression": {"key": "compression", "name": "Compressed video", "severity": 0.5},
}

BANDS = ["easy", "medium", "hard", "expert"]
BAND_NAMES = {"easy": "Easy", "medium": "Medium", "hard": "Hard", "expert": "Expert"}

# --------------------------------------------------------------------------------------
# Question categories
# --------------------------------------------------------------------------------------
CATEGORIES = {
    "detection": {"key": "detection", "name": "Spot the hazard", "capability": "Perception", "base": 0.10,
                  "description": "Is a specific kind of hazard present at all."},
    "counting": {"key": "counting", "name": "Counting", "capability": "Perception", "base": 0.30,
                 "description": "How many people or objects match a description."},
    "ppe": {"key": "ppe", "name": "Protective equipment", "capability": "Perception", "base": 0.30,
            "description": "Which workers are missing required equipment."},
    "relation": {"key": "relation", "name": "Who is closest", "capability": "Spatial reasoning", "base": 0.40,
                 "description": "Relative position between people and vehicles."},
    "measurement": {"key": "measurement", "name": "Measure with the scale bar", "capability": "Spatial reasoning", "base": 0.60,
                    "description": "Read real distances from the image."},
    "rule": {"key": "rule", "name": "Apply a site rule", "capability": "Rule application", "base": 0.50,
             "description": "Decide whether a specific rule is broken and by whom."},
    "route": {"key": "route", "name": "Walking route", "capability": "Spatial reasoning", "base": 0.70,
              "description": "Find the nearest exit on foot, around obstacles."},
    "triage": {"key": "triage", "name": "What to fix first", "capability": "Rule application", "base": 0.60,
               "description": "Pick the most serious problem in the scene."},
    "audit": {"key": "audit", "name": "Full inspection", "capability": "Rule application", "base": 0.90,
              "description": "List every violation in the scene."},
}

CAPABILITIES = ["Perception", "Spatial reasoning", "Rule application"]

TWIN_KINDS = {
    "threshold": {"key": "threshold", "name": "Threshold twin", "description": "One worker moved across the separation limit. The answer must change."},
    "condition": {"key": "condition", "name": "Condition twin", "description": "Same scene under harder camera conditions. The answer must stay the same."},
    "depiction": {"key": "depiction", "name": "Depiction twin", "description": "Same scene drawn as the other view. The answer must stay the same."},
}

FAILURES = {
    "missed_hazard": {"name": "Missed hazard", "description": "Said the scene was safe when it was not."},
    "false_alarm": {"name": "False alarm", "description": "Reported a hazard that is not there."},
    "wrong_object": {"name": "Wrong person or object", "description": "Right verdict, but pointed at the wrong thing."},
    "miscount": {"name": "Miscount", "description": "Counted the wrong number."},
    "measurement_error": {"name": "Measurement error", "description": "Distance read from the image was too far off."},
    "route_shortcut": {"name": "Cut through obstacles", "description": "Chose the exit that is closest in a straight line, not on foot."},
    "invented_object": {"name": "Invented object", "description": "Mentioned a person or object that does not exist."},
    "format_failure": {"name": "Unusable answer", "description": "The answer could not be read."},
    "refusal": {"name": "Declined to answer", "description": "The model refused the question."},
    "no_response": {"name": "No response", "description": "The model did not reply in time."},
    "incomplete_audit": {"name": "Incomplete inspection", "description": "Found some violations but missed or invented others."},
    "wrong_priority": {"name": "Wrong priority", "description": "Picked a less serious problem to fix first."},
}

DEFAULT_SUITE_CONFIG = {
    "scenes": 24,
    "questions_per_scene": 4,
    "environments": ["warehouse"],
    "views": ["camera", "angled", "plan"],
    "conditions": ["clear", "low_light", "glare", "noise", "blur", "haze", "dirty_lens", "compression"],
    "difficulty_mix": {"easy": 25, "medium": 35, "hard": 25, "expert": 15},
    "categories": list(CATEGORIES.keys()),
    "twins": ["threshold", "condition", "depiction"],
    "twin_rate": 0.35,
}
