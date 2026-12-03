"""Nested monthly evaluation of match-model designs, within the development archive."""

from itertools import product

import numpy as np
import pandas as pd

from csmpa.model.protocol import DEVELOPMENT_END
from csmpa.model.train import SymmetricModel, make_logreg, metrics, recency_weights

DAY = 86400


def _fit(rows, columns, c, half_life, cutoff):
    weights = recency_weights(rows.ts.to_numpy(), cutoff, half_life)
    return SymmetricModel(lambda: make_logreg(c)).fit(
        rows[columns].to_numpy(), rows.y.astype(int).to_numpy(), weights)


def select_design(past, cutoff, designs):
    """Choose features, regularization, recency and calibration without access to the outer month."""
    validation_start = int((pd.Timestamp(cutoff, unit="s", tz="UTC") - pd.DateOffset(months=3)).timestamp())
    training = past[past.ts < validation_start]
    validation = past[(past.ts >= validation_start) & (past.ts < cutoff) & (past.is_s_tier == 1)]
    if len(training) < 100 or len(validation) < 20:
        return None
    best_loss, best = float("inf"), None
    for (name, columns), c, half_life in product(designs.items(), (0.02, 0.5), (180, 365)):
        model = _fit(training, columns, c, half_life, validation_start)
        p = model.predict_proba(validation[columns].to_numpy())
        logits = np.log(p / (1 - p))
        for temperature in (0.88, 1.0):
            calibrated = 1 / (1 + np.exp(-temperature * logits))
            loss = metrics(validation.y.to_numpy(), calibrated)["log_loss"]
            if loss < best_loss:
                best_loss, best = loss, (name, c, half_life, temperature)
    return best


def nested_walk_forward(feats, designs, start_month="2025-01"):
    done = feats[feats.y.notna() & (feats.ts < DEVELOPMENT_END)].copy()
    done = done[done.ts >= done.ts.min() + 60 * DAY]
    done["month"] = pd.to_datetime(done.ts, unit="s", utc=True).dt.strftime("%Y-%m")
    predictions = []
    for month, test in done[(done.month >= start_month) & (done.is_s_tier == 1)].groupby("month"):
        cutoff = int(pd.Timestamp(month + "-01", tz="UTC").timestamp())
        past = done[done.ts < cutoff]
        choice = select_design(past, cutoff, designs)
        if choice is None:
            continue
        name, c, half_life, temperature = choice
        model = _fit(past, designs[name], c, half_life, cutoff)
        model.temperature = temperature
        predictions.append(test[["match_id", "month", "y"]].assign(
            p_model=model.predict_proba(test[designs[name]].to_numpy()), design=name, C=c,
            half_life_days=half_life, temperature=temperature))
    return pd.concat(predictions, ignore_index=True) if predictions else pd.DataFrame()


def print_report(rows):
    if rows.empty:
        print("Insufficient prior training or validation matches.")
        return
    print(rows.groupby(["month", "design", "C", "half_life_days", "temperature"]).size().to_string())
    print("Nested development replay (match model):", metrics(rows.y.to_numpy(), rows.p_model.to_numpy()))
