"""Train and evaluate match-winner models with an honest, time-based split.

Training uses every finished candidate match before the cutoff; evaluation uses only
S-tier matches after it, which is the population the website predicts.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, log_loss
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from csmpa.features.build import FEATURE_NAMES
from csmpa.features.elo import expected, series_win_prob

EPS = 1e-6


# ----------------------------------------------------------------------------- models


class SymmetricModel:
    """Wraps a classifier so that P(team1 wins | x) = 1 - P(team1 wins | -x).

    Trained on both orientations of every match; predictions average the two.
    """

    def __init__(self, make):
        self.make = make
        self.model = None

    def fit(self, X: np.ndarray, y: np.ndarray) -> "SymmetricModel":
        self.model = self.make().fit(np.vstack([X, -X]), np.concatenate([y, 1 - y]))
        return self

    def predict_proba(self, X: np.ndarray) -> np.ndarray:
        p = self.model.predict_proba(X)[:, 1]
        q = self.model.predict_proba(-X)[:, 1]
        return (p + (1 - q)) / 2


def make_logreg():
    return make_pipeline(StandardScaler(with_mean=False), LogisticRegression(C=0.5, fit_intercept=False, max_iter=1000))


def make_gbm():
    return HistGradientBoostingClassifier(max_depth=3, learning_rate=0.05, max_iter=200, min_samples_leaf=30, l2_regularization=1.0)


MODELS = {"Logistic regression": make_logreg, "Gradient boosting": make_gbm}


def elo_prob(df: pd.DataFrame) -> np.ndarray:
    return np.array([series_win_prob(expected(a, b), bo) for a, b, bo in zip(df.team1_elo, df.team2_elo, df.best_of)])


def rank_pick(df: pd.DataFrame) -> np.ndarray:
    """Higher HLTV-ranked team wins (ties -> 0.5)."""
    return np.where(df.team1_hltv_rank < df.team2_hltv_rank, 1.0, np.where(df.team1_hltv_rank > df.team2_hltv_rank, 0.0, 0.5))


# ----------------------------------------------------------------------------- metrics


def metrics(y: np.ndarray, p: np.ndarray, probabilistic: bool = True) -> dict:
    # A coin-flip prediction (p == 0.5) counts as half right.
    out = {"n": int(len(y)), "accuracy": float(np.mean(np.where(p == 0.5, 0.5, (p > 0.5) == (y == 1))))}
    if probabilistic and len(np.unique(y)) > 1:
        pc = np.clip(p, EPS, 1 - EPS)
        out["log_loss"] = float(log_loss(y, pc, labels=[0, 1]))
        out["brier"] = float(brier_score_loss(y, pc))
    else:
        out["log_loss"] = out["brier"] = None
    return out


def calibration(y: np.ndarray, p: np.ndarray, bins: int = 5) -> list[dict]:
    """Fold predictions onto the favourite's side (p >= 0.5) and bin them."""
    fav_p = np.maximum(p, 1 - p)
    fav_won = np.where(p >= 0.5, y, 1 - y)
    edges = np.linspace(0.5, 1.0, bins + 1)
    out = []
    for lo, hi in zip(edges[:-1], edges[1:]):
        mask = (fav_p >= lo) & ((fav_p < hi) | (hi == 1.0))
        if mask.sum():
            out.append({"bin_low": round(lo, 2), "bin_high": round(hi, 2), "predicted": float(fav_p[mask].mean()),
                        "actual": float(fav_won[mask].mean()), "n": int(mask.sum())})
    return out


# ----------------------------------------------------------------------------- evaluation


@dataclass
class Evaluation:
    cutoff_ts: int
    table: list[dict]                 # one row per model/baseline
    test_predictions: pd.DataFrame    # match_id, p_<model> for the S-tier test set
    calibration: list[dict]
    best_model: str


def split_cutoff(feats: pd.DataFrame, test_share: float = 0.35) -> int:
    s_tier = feats[(feats.is_s_tier == 1) & feats.y.notna()].sort_values("ts")
    return int(s_tier.ts.iloc[int(len(s_tier) * (1 - test_share))])


def evaluate(feats: pd.DataFrame, cutoff_ts: int | None = None, warmup_days: int = 60) -> Evaluation:
    done = feats[feats.y.notna()].copy()
    done["y"] = done.y.astype(int)
    cutoff_ts = cutoff_ts or split_cutoff(feats)
    start = done.ts.min() + warmup_days * 86400  # skip the first weeks: ratings have not settled yet
    train = done[(done.ts < cutoff_ts) & (done.ts >= start)]
    if len(train) < 100:  # small samples (development): keep the warm-up period rather than train on nothing
        train = done[done.ts < cutoff_ts]
    test = done[(done.ts >= cutoff_ts) & (done.is_s_tier == 1)]
    y = test.y.to_numpy()

    preds = {"match_id": test.match_id.to_numpy()}
    table = [
        {"name": "Higher HLTV rank wins", "kind": "baseline", **metrics(y, rank_pick(test), probabilistic=False)},
        {"name": "Elo", "kind": "baseline", **metrics(y, elo_prob(test))},
    ]
    preds["p_Elo"] = elo_prob(test)
    for name, make in MODELS.items():
        model = SymmetricModel(make).fit(train[FEATURE_NAMES].to_numpy(), train.y.to_numpy())
        p = model.predict_proba(test[FEATURE_NAMES].to_numpy())
        preds[f"p_{name}"] = p
        table.append({"name": name, "kind": "model", **metrics(y, p)})

    models = [r for r in table if r["kind"] == "model" and r["log_loss"] is not None]
    best = min(models, key=lambda r: r["log_loss"])["name"] if models else "Logistic regression"
    pred_df = pd.DataFrame(preds)
    return Evaluation(cutoff_ts, table, pred_df, calibration(y, pred_df[f"p_{best}"].to_numpy()), best)


def fit_final(feats: pd.DataFrame, name: str = "Logistic regression") -> SymmetricModel:
    done = feats[feats.y.notna()]
    start = done.ts.min() + 60 * 86400
    train = done[done.ts >= start] if (done.ts >= start).sum() >= 50 else done
    return SymmetricModel(MODELS[name]).fit(train[FEATURE_NAMES].to_numpy(), train.y.astype(int).to_numpy())


def explain(model: SymmetricModel, x: np.ndarray) -> list[tuple[str, float]]:
    """Per-feature contribution to the log-odds of team1 winning (logistic regression only)."""
    pipe = model.model
    if not hasattr(pipe, "named_steps"):
        return []
    scaler, lr = pipe.named_steps["standardscaler"], pipe.named_steps["logisticregression"]
    contrib = (x / scaler.scale_) * lr.coef_[0]
    return sorted(zip(FEATURE_NAMES, contrib), key=lambda t: -abs(t[1]))
