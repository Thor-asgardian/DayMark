"""Small, read-only runtime for both trained models. No training on requests."""

import json
from functools import lru_cache
from math import exp
from pathlib import Path

FOLDER = Path(__file__).resolve().parent
FIELDS = ["workdays", "hours", "open_tasks", "priority"]
PRIORITIES = {"low": 0, "medium": 1, "high": 2}
BOUNDS = [(1, 15), (1, 60), (0, 12), (0, 2)]


def vector(workdays, hours, open_tasks, priority):
    return [workdays, hours, open_tasks, PRIORITIES[priority]]


def supported(inputs):
    return len(inputs) == len(BOUNDS) and all(
        lo <= x <= hi for x, (lo, hi) in zip(inputs, BOUNDS)
    )


@lru_cache(maxsize=2)
def load(source="synthetic"):
    if source not in ("synthetic", "local"):
        raise ValueError("Unknown model source")
    data = json.loads((FOLDER / (source + ".json")).read_text(encoding="utf-8"))
    if data["fields"] != FIELDS or data["source"] != source or not data["trees"]:
        raise ValueError("Incompatible model file")
    return data


def probability(data, inputs):
    """Walk each fitted tree and average the positive-class leaf probabilities."""
    if not supported(inputs):
        raise ValueError("Inputs outside the supported range")
    total = 0.0
    for tree in data["trees"]:
        node = tree
        while isinstance(node, list):
            feature, split, left, right = node
            node = left if inputs[feature] <= split else right
        total += node
    return total / len(data["trees"])


def logistic_probability(data, inputs):
    if not supported(inputs):
        raise ValueError("Inputs outside the supported range")
    z = data["bias"] + sum(x * w for x, w in zip(inputs, data["weights"]))
    return 1 / (1 + exp(-z)) if z >= 0 else exp(z) / (1 + exp(z))


def score(data, inputs, algorithm="forest"):
    p = (
        logistic_probability(data, inputs)
        if algorithm == "logistic"
        else probability(data, inputs)
    )
    return {"percent": round(100 * p, 1), "flag": p >= 0.5}
