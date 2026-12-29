"""Offline experiment. Run python -m learning.train from the project folder."""

import csv
import json
import random
from datetime import date, timedelta

from .model import FIELDS, FOLDER, logistic_probability, probability, supported, vector

SEED = 42
COLUMNS = ["assigned", "due", *FIELDS, "missed"]


def simulated_tasks():
    """Fictional weekday plans. Generate capacity, actual effort and blockers privately."""
    rng = random.Random(SEED)
    start = date(2024, 1, 1)
    for i in range(3000):
        day = i // 5
        assigned = start + timedelta(days=day + 2 * (day // 5))
        workdays = rng.randint(1, 15)
        due = assigned + timedelta(
            days=workdays - 1 + 2 * ((assigned.weekday() + workdays - 1) // 5)
        )
        hours = rng.randint(1, 60)
        parallel = rng.randint(0, 12)
        priority = rng.choice(["low", "medium", "high"])
        # Hidden random variables drive outcomes. They are never sent to the model.
        capacity = max(
            0.8,
            rng.gauss(
                6.8
                - 0.27 * parallel
                + {"low": -0.55, "medium": 0, "high": 0.55}[priority],
                1.0,
            ),
        )
        actual = hours * rng.lognormvariate(0, 0.39)
        blocked = rng.randint(1, 3) if rng.random() < 0.16 else 0
        missed = int(actual > max(0, workdays - blocked) * capacity)
        yield {
            "assigned": assigned,
            "due": due,
            "workdays": workdays,
            "hours": hours,
            "open_tasks": parallel,
            "priority": priority,
            "missed": missed,
        }


def features(row):
    return vector(*(row[k] for k in FIELDS))


def partition(rows):
    rows = sorted(rows, key=lambda r: r["assigned"])
    if len(rows) < 100:
        raise ValueError(
            "Need at least 100 eligible tasks with original deadlines in the past."
        )
    # A model fitted at cutoff could only know the outcome of already matured tasks.
    cutoff = rows[int(len(rows) * 0.8)]["assigned"]
    train = [r for r in rows if r["due"] < cutoff]
    test = [r for r in rows if r["assigned"] >= cutoff]
    for part, minimum in ((train, 60), (test, 20)):
        if len(part) < minimum or len({r["missed"] for r in part}) < 2:
            raise ValueError(
                "Need both outcomes and sufficient history across dates (60 train, 20 test after filtering)."
            )
    return train, test, cutoff


def export_tree(tree, idx=0):
    left = int(tree.children_left[idx])
    if left == -1:
        values = tree.value[idx, 0]
        return float(values[1] / values.sum())
    return [
        int(tree.feature[idx]),
        float(tree.threshold[idx]),
        export_tree(tree, left),
        export_tree(tree, int(tree.children_right[idx])),
    ]


def evaluate(y, probs):
    from sklearn.metrics import (
        accuracy_score,
        confusion_matrix,
        precision_recall_fscore_support,
        roc_auc_score,
    )

    pred = (probs >= 0.5).astype(int)
    precision, recall, f1, _ = precision_recall_fscore_support(
        y, pred, average="binary", zero_division=0
    )
    tn, fp, fn, tp = confusion_matrix(y, pred, labels=[0, 1]).ravel().tolist()
    return {
        "accuracy": round(100 * accuracy_score(y, pred), 1),
        "precision": round(100 * precision, 1),
        "recall": round(100 * recall, 1),
        "f1": round(100 * f1, 1),
        "auc": round(float(roc_auc_score(y, probs)), 3),
        "tn": tn,
        "fp": fp,
        "fn": fn,
        "tp": tp,
    }


def train_model(rows, source):
    import numpy as np
    import sklearn
    from sklearn.dummy import DummyClassifier
    from sklearn.ensemble import RandomForestClassifier
    from sklearn.linear_model import LogisticRegression

    if source not in ("synthetic", "local"):
        raise ValueError("Invalid source")
    if any(
        not supported(features(r))
        or r["assigned"] > r["due"]
        or r["missed"] not in (0, 1)
        for r in rows
    ):
        raise ValueError("Invalid task history")
    train, test, cutoff = partition(rows)
    x, y = [features(r) for r in train], [r["missed"] for r in train]
    xt, yt = [features(r) for r in test], [r["missed"] for r in test]
    forest = RandomForestClassifier(
        n_estimators=80, max_depth=7, min_samples_leaf=8, random_state=SEED, n_jobs=1
    )
    models = {
        "majority": DummyClassifier(strategy="most_frequent"),
        "logistic": LogisticRegression(max_iter=1000),
        "forest": forest,
    }
    results = {}
    for name, model in models.items():
        model.fit(x, y)
        results[name] = evaluate(yt, model.predict_proba(xt)[:, 1])
    artifact = {
        "source": source,
        "sklearn": sklearn.__version__,
        "seed": SEED,
        "fields": FIELDS,
        "total": len(rows),
        "training": len(train),
        "testing": len(test),
        "gap": len(rows) - len(test) - len(train),
        "cutoff": str(cutoff),
        "results": results,
        "weights": models["logistic"].coef_[0].tolist(),
        "bias": float(models["logistic"].intercept_[0]),
        "trees": [export_tree(tree.tree_) for tree in forest.estimators_],
    }
    # Verify JSON inference against scikit-learn on every row before writing anything.
    exported = json.loads(json.dumps(artifact))
    inputs = [features(r) for r in rows]
    observed = [probability(exported, v) for v in inputs]
    np.testing.assert_allclose(
        observed, forest.predict_proba(inputs)[:, 1], atol=1e-12, rtol=0
    )
    np.testing.assert_allclose(
        [logistic_probability(exported, v) for v in inputs],
        models["logistic"].predict_proba(inputs)[:, 1],
        atol=1e-12,
        rtol=0,
    )
    return artifact


def save(artifact):
    path = FOLDER / (artifact["source"] + ".json")
    tmp = path.with_suffix(".tmp")
    tmp.write_text(
        json.dumps(artifact, separators=(",", ":"), allow_nan=False), encoding="utf-8"
    )
    tmp.replace(path)
    print(json.dumps({k: v for k, v in artifact.items() if k != "trees"}, indent=2))


def main():
    rows = list(simulated_tasks())
    artifact = train_model(rows, "synthetic")
    with (FOLDER / "simulated_tasks.csv").open(
        "w", newline="", encoding="utf-8"
    ) as stream:
        writer = csv.DictWriter(stream, fieldnames=[*COLUMNS, "split"])
        writer.writeheader()
        for row in rows:
            cutoff = artifact["cutoff"]
            split = (
                "test"
                if str(row["assigned"]) >= cutoff
                else "train"
                if str(row["due"]) < cutoff
                else "excluded"
            )
            writer.writerow(dict(row, split=split))
    save(artifact)


if __name__ == "__main__":
    main()
