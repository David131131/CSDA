"""Hyperparameter search on a validation period, leaving the test period untouched.

    python scripts/tune.py [--db data/csmpa.db]

Periods (by match time, S-tier matches only for scoring):
  train       everything before the validation start
  validation  the last 30% of S-tier matches before the test cutoff
  test        S-tier matches from the test cutoff on (only scored once, at the end)
"""

from __future__ import annotations

import argparse
import itertools
import sqlite3
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from csmpa.features.build import FEATURE_NAMES, build_features, load_tables  # noqa: E402
from csmpa.features.elo import EloConfig  # noqa: E402
from csmpa.model.train import SymmetricModel, metrics, split_cutoff  # noqa: E402
from sklearn.linear_model import LogisticRegression  # noqa: E402
from sklearn.pipeline import make_pipeline  # noqa: E402
from sklearn.preprocessing import StandardScaler  # noqa: E402

DAY = 86400


def periods(feats: pd.DataFrame, test_cutoff: int, val_share: float = 0.3):
    done = feats[feats.y.notna()].copy()
    done["y"] = done.y.astype(int)
    s_pre = done[(done.is_s_tier == 1) & (done.ts < test_cutoff)].sort_values("ts")
    val_start = int(s_pre.ts.iloc[int(len(s_pre) * (1 - val_share))])
    start = done.ts.min() + 60 * DAY
    train = done[(done.ts >= start) & (done.ts < val_start)]
    val = done[(done.ts >= val_start) & (done.ts < test_cutoff) & (done.is_s_tier == 1)]
    return done, train, val, val_start


def logreg(C):
    return lambda: make_pipeline(StandardScaler(with_mean=False), LogisticRegression(C=C, fit_intercept=False, max_iter=2000))


def weights(df: pd.DataFrame, ref_ts: int, half_life_days: float | None, s_tier_weight: float) -> np.ndarray:
    w = np.ones(len(df))
    if half_life_days:
        w *= 0.5 ** ((ref_ts - df.ts.to_numpy()) / (half_life_days * DAY))
    w *= np.where(df.is_s_tier.to_numpy() == 1, s_tier_weight, 1.0)
    return w


def score(train, val, cols, C, half_life, s_w):
    m = SymmetricModel(logreg(C)).fit(train[cols].to_numpy(), train.y.to_numpy(),
                                      weights(train, int(val.ts.min()), half_life, s_w))
    return metrics(val.y.to_numpy(), m.predict_proba(val[cols].to_numpy())), m


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="data/csmpa.db")
    args = ap.parse_args()
    tables = load_tables(sqlite3.connect(args.db))

    # 1. Elo / map-offset settings: rebuild features for each, score the default model on validation.
    print("== Elo and map settings (validation log loss)")
    best = None
    feats_by_cfg = {}
    for k, k_map in itertools.product([12, 24], [6, 12, 20]):
        feats, _ = build_features(tables, EloConfig(k=k, k_map=k_map))
        test_cutoff = split_cutoff(feats)
        _, train, val, _ = periods(feats, test_cutoff)
        r, _ = score(train, val, FEATURE_NAMES, 0.5, None, 1.0)
        feats_by_cfg[(k, k_map)] = feats
        print(f"  k={k:<3} k_map={k_map:<3} logloss={r['log_loss']:.4f} acc={r['accuracy']:.3f}")
        if best is None or r["log_loss"] < best[0]:
            best = (r["log_loss"], (k, k_map))
    k, k_map = best[1]
    feats = feats_by_cfg[(k, k_map)]
    test_cutoff = split_cutoff(feats)
    done, train, val, val_start = periods(feats, test_cutoff)
    print(f"  -> k={k}, k_map={k_map}")

    # 2. Regularisation, recency weighting, S-tier weighting.
    print("== Model settings")
    grid = []
    for C, hl, s_w in itertools.product([0.02, 0.05, 0.1, 0.5, 2.0], [None, 180, 365], [1.0, 2.0]):
        r, _ = score(train, val, FEATURE_NAMES, C, hl, s_w)
        grid.append((r["log_loss"], r["accuracy"], C, hl, s_w))
    grid.sort(key=lambda g: g[0])
    for g in grid[:5]:
        print(f"  logloss={g[0]:.4f} acc={g[1]:.3f} C={g[2]} half_life={g[3]} s_tier_weight={g[4]}")
    _, _, C, hl, s_w = grid[0]

    # 3. Backward feature elimination: drop a feature while validation log loss does not get worse.
    print("== Feature selection")
    cols = list(FEATURE_NAMES)
    base = score(train, val, cols, C, hl, s_w)[0]["log_loss"]
    improved = True
    while improved and len(cols) > 3:
        improved = False
        trials = [(score(train, val, [c for c in cols if c != f], C, hl, s_w)[0]["log_loss"], f) for f in cols]
        ll, f = min(trials)
        if ll <= base - 1e-4:
            cols.remove(f)
            base = ll
            improved = True
            print(f"  drop {f:24s} -> logloss={ll:.4f}")
    print(f"  kept {len(cols)}: {cols}")

    # 4. Calibration: temperature on the log-odds, fitted on validation predictions.
    r, model = score(train, val, cols, C, hl, s_w)
    p = np.clip(model.predict_proba(val[cols].to_numpy()), 1e-6, 1 - 1e-6)
    logit = np.log(p / (1 - p))
    temps = np.linspace(0.6, 1.4, 41)
    lls = [metrics(val.y.to_numpy(), 1 / (1 + np.exp(-logit * t)))["log_loss"] for t in temps]
    temp = float(temps[int(np.argmin(lls))])
    print(f"== Calibration temperature {temp:.2f} (validation logloss {min(lls):.4f} vs {r['log_loss']:.4f})")

    # 5. Final: retrain on train+validation, score once on the test period.
    full_train = done[(done.ts >= done.ts.min() + 60 * DAY) & (done.ts < test_cutoff)]
    test = done[(done.ts >= test_cutoff) & (done.is_s_tier == 1)]
    final = SymmetricModel(logreg(C)).fit(full_train[cols].to_numpy(), full_train.y.to_numpy(),
                                          weights(full_train, test_cutoff, hl, s_w))
    pt = np.clip(final.predict_proba(test[cols].to_numpy()), 1e-6, 1 - 1e-6)
    pt = 1 / (1 + np.exp(-np.log(pt / (1 - pt)) * temp))
    print("== TEST (scored once)", metrics(test.y.to_numpy(), pt))
    print(f"SETTINGS k={k} k_map={k_map} C={C} half_life={hl} s_tier_weight={s_w} temperature={temp:.2f} features={cols}")


if __name__ == "__main__":
    main()
