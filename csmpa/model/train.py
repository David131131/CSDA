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

    def __init__(self, make, temperature: float = 1.0):
        self.make = make
        self.model = None
        self.temperature = temperature  # < 1 pulls probabilities toward 50% (fixes overconfidence)

    def fit(self, X: np.ndarray, y: np.ndarray, sample_weight: np.ndarray | None = None) -> "SymmetricModel":
        self.model = self.make()
        kw = {}
        if sample_weight is not None:
            w = np.concatenate([sample_weight, sample_weight])
            step = self.model.steps[-1][0] if hasattr(self.model, "steps") else None
            kw = {f"{step}__sample_weight": w} if step else {"sample_weight": w}
        self.model.fit(np.vstack([X, -X]), np.concatenate([y, 1 - y]), **kw)
        return self

    def predict_proba(self, X: np.ndarray) -> np.ndarray:
        p = self.model.predict_proba(X)[:, 1]
        q = self.model.predict_proba(-X)[:, 1]
        p = np.clip((p + (1 - q)) / 2, 1e-6, 1 - 1e-6)
        if self.temperature != 1.0:
            p = 1 / (1 + np.exp(-np.log(p / (1 - p)) * self.temperature))
        return p


def make_logreg(C: float = 0.5):
    return make_pipeline(StandardScaler(with_mean=False), LogisticRegression(C=C, fit_intercept=False, max_iter=2000))


# Published model, chosen by scripts/tune.py on the validation period (2025-05-24 to 2025-12-03),
# never on the test period. Backward elimination kept these seven features.
MODEL_FEATURES = ["veto_logit", "map_adv", "player_rating_diff", "depth_diff",
                  "experience_diff", "event_form_diff", "load_7d_diff"]
TUNED = {"C": 0.02, "half_life_days": 180, "temperature": 0.88}
PUBLISHED_MODEL = "Logistic regression (tuned)"  # the match-level model
ENSEMBLE = "Ensemble: match + map model"       # what the site publishes when map data is available
MAP_MODEL_NAME = "Map model + veto simulation"


def recency_weights(ts: np.ndarray, ref_ts: int, half_life_days: float) -> np.ndarray:
    return 0.5 ** ((ref_ts - ts) / (half_life_days * 86400))


def fit_tuned(train: pd.DataFrame, ref_ts: int) -> SymmetricModel:
    model = SymmetricModel(lambda: make_logreg(TUNED["C"]), temperature=TUNED["temperature"])
    w = recency_weights(train.ts.to_numpy(), ref_ts, TUNED["half_life_days"])
    return model.fit(train[MODEL_FEATURES].to_numpy(), train.y.astype(int).to_numpy(), w)


def make_gbm():
    return HistGradientBoostingClassifier(max_depth=3, learning_rate=0.05, max_iter=200, min_samples_leaf=30, l2_regularization=1.0)


MODELS = {"Logistic regression (all features)": make_logreg, "Gradient boosting": make_gbm}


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


def evaluate(feats: pd.DataFrame, cutoff_ts: int | None = None, warmup_days: int = 60, ctx=None) -> Evaluation:
    """`ctx` (a csmpa.model.map_model.MapContext) adds the map model and the published ensemble."""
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
    p = fit_tuned(train, cutoff_ts).predict_proba(test[MODEL_FEATURES].to_numpy())
    preds[f"p_{PUBLISHED_MODEL}"] = p
    table.append({"name": PUBLISHED_MODEL, "kind": "model", **metrics(y, p)})

    published = PUBLISHED_MODEL
    if ctx is not None:
        from csmpa.model.map_model import fit_map_model, series_prob

        rows = ctx.training_rows()
        map_train = rows[(rows.ts < cutoff_ts) & (rows.ts >= start)]
        if len(map_train) < 200:
            map_train = rows[rows.ts < cutoff_ts]
        map_model = fit_map_model(map_train, cutoff_ts)
        pm = np.array([series_prob(ctx, map_model, mid)[0] for mid in test.match_id])
        preds[f"p_{MAP_MODEL_NAME}"] = pm
        table.append({"name": MAP_MODEL_NAME, "kind": "model", **metrics(y, pm)})
        preds[f"p_{ENSEMBLE}"] = ens = (p + pm) / 2
        table.append({"name": ENSEMBLE, "kind": "model", **metrics(y, ens)})
        published = ENSEMBLE

    pred_df = pd.DataFrame(preds)
    return Evaluation(cutoff_ts, table, pred_df, calibration(y, pred_df[f"p_{published}"].to_numpy()), published)


def fit_final(feats: pd.DataFrame) -> SymmetricModel:
    """The published model, trained on every finished match (after the warm-up)."""
    done = feats[feats.y.notna()]
    start = done.ts.min() + 60 * 86400
    train = done[done.ts >= start] if (done.ts >= start).sum() >= 50 else done
    return fit_tuned(train, int(done.ts.max()))


def explain(model: SymmetricModel, x: np.ndarray, cols: list[str] = MODEL_FEATURES) -> list[tuple[str, float]]:
    """Per-feature contribution to the log-odds of team1 winning (logistic regression only)."""
    pipe = model.model
    if not hasattr(pipe, "named_steps"):
        return []
    scaler, lr = pipe.named_steps["standardscaler"], pipe.named_steps["logisticregression"]
    contrib = (x / scaler.scale_) * lr.coef_[0] * model.temperature
    return sorted(zip(cols, contrib), key=lambda t: -abs(t[1]))
