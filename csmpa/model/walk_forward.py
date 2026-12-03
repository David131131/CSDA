"""Walk-forward (rolling-origin) backtest with bootstrap confidence intervals.

    python -m csmpa.model.walk_forward [--db data/csmpa.db] [--from 2025-01] [--out web/data/eda]

For every calendar month from --from on, the published model is retrained on all finished
matches before the first day of that month and scored on that month's S-tier matches.
The historical cohorts were inspected during model selection. This is a development
diagnostic. Independent scoring uses archived forecasts of the frozen revision.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd

from csmpa.features.build import build_features, load_tables
from csmpa.model.map_model import MapContext, fit_map_model, series_prob
from csmpa.model.protocol import DEVELOPMENT_END
from csmpa.model.train import MODEL_FEATURES, elo_prob, fit_tuned, rank_pick

DAY = 86400



def walk_forward(feats: pd.DataFrame, start_month: str, warmup_days: int = 60, ctx=None) -> pd.DataFrame:
    """With `ctx` (MapContext), p_model is the published ensemble of the match and map models;
    p_match and p_map hold its two halves."""
    done = feats[feats.y.notna() & (feats.ts < DEVELOPMENT_END)].copy()
    done["y"] = done.y.astype(int)
    done["month"] = pd.to_datetime(done.ts, unit="s").dt.strftime("%Y-%m")
    first = done.ts.min() + warmup_days * DAY
    out = []
    for month in sorted(m for m in done.month.unique() if m >= start_month):
        cut = int(pd.Timestamp(month + "-01").timestamp())
        train = done[(done.ts >= first) & (done.ts < cut)]
        test = done[(done.month == month) & (done.is_s_tier == 1)]
        if len(test) == 0 or len(train) < 200:
            continue
        p_match = fit_tuned(train, cut).predict_proba(test[MODEL_FEATURES].to_numpy())
        frame = {"match_id": test.match_id.to_numpy(), "month": month, "y": test.y.to_numpy(),
                 "p_model": p_match, "p_match": p_match, "p_elo": elo_prob(test), "p_rank": rank_pick(test)}
        if ctx is not None:
            rows = ctx.training_rows()
            map_model = fit_map_model(rows[(rows.ts >= first) & (rows.ts < cut)], cut)
            frame["p_map"] = np.array([series_prob(ctx, map_model, mid)[0] for mid in test.match_id])
            frame["p_model"] = (p_match + frame["p_map"]) / 2
        out.append(pd.DataFrame(frame))
    if not out:
        return pd.DataFrame(columns=["match_id", "month", "y", "p_model", "p_match", "p_elo", "p_rank"])
    return pd.concat(out, ignore_index=True)


def _acc(y, p):
    return np.where(p == 0.5, 0.5, (p > 0.5) == (y == 1)).astype(float)


def _ll(y, p):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return -(y * np.log(p) + (1 - y) * np.log(1 - p))


def summarize(df: pd.DataFrame, n_boot: int = 5000, seed: int = 0) -> dict:
    """Accuracy and log loss with 95% bootstrap intervals, plus paired differences to the baselines."""
    rng = np.random.default_rng(seed)
    y = df.y.to_numpy()
    acc = {k: _acc(y, df[f"p_{k}"].to_numpy()) for k in ("model", "elo", "rank")}
    ll = {k: _ll(y, df[f"p_{k}"].to_numpy()) for k in ("model", "elo")}
    idx = rng.integers(0, len(y), size=(n_boot, len(y)))

    def ci(values):
        boots = values[idx].mean(axis=1)
        return [round(float(values.mean()), 4), round(float(np.percentile(boots, 2.5)), 4),
                round(float(np.percentile(boots, 97.5)), 4)]

    return {
        "n": int(len(y)),
        "accuracy": {k: ci(v) for k, v in acc.items()},
        "log_loss": {k: ci(v) for k, v in ll.items()},
        "model_minus_rank_accuracy": ci(acc["model"] - acc["rank"]),
        "model_minus_elo_accuracy": ci(acc["model"] - acc["elo"]),
        "model_minus_elo_log_loss": ci(ll["model"] - ll["elo"]),
    }


def chart(df: pd.DataFrame) -> dict:
    pts = {k: [] for k in ("model", "elo", "rank")}
    s = summarize(df)
    acc, gap = s["accuracy"], s["model_minus_rank_accuracy"]
    pct = lambda v: f"{v * 100:.1f}%"  # noqa: E731
    for month, g in df.groupby("month"):
        if len(g) < 15:  # a handful of matches says nothing
            continue
        y = g.y.to_numpy()
        for k in pts:
            pts[k].append({"month": month, "accuracy": round(float(_acc(y, g[f"p_{k}"].to_numpy()).mean()), 3), "n": len(g)})
    names = {"model": "Model", "elo": "Elo", "rank": "Higher HLTV rank"}
    return {"id": "walk-forward", "title": "Month by month: model vs baselines",
            "description": f"Development replay over {s['n']} S-tier matches: before each month the model is retrained "
                           f"on everything played earlier, then predicts that month's matches. Overall: model "
                           f"{pct(acc['model'][0])}, Elo {pct(acc['elo'][0])}, higher HLTV rank {pct(acc['rank'][0])}. "
                           f"The model's edge over the ranking is {gap[0] * 100:+.1f} points (95% interval "
                           f"{gap[1] * 100:+.1f} to {gap[2] * 100:+.1f}). These matches informed model design. "
                           "Months with fewer than 15 matches are hidden.",
            "description_zh": f"开发期逐月回测共 {s['n']} 场 S 级比赛。每月开始前用此前比赛重新训练。"
                              f"总体准确率为模型 {pct(acc['model'][0])}、Elo {pct(acc['elo'][0])}、排名基线 {pct(acc['rank'][0])}。"
                              f"模型与排名的差值为 {gap[0]*100:+.1f} 个百分点，95% 区间为 {gap[1]*100:+.1f} 至 {gap[2]*100:+.1f}。"
                              "这些比赛参与过模型设计。图中仅显示至少有 15 场比赛的月份。",
            "chart": "line", "x": {"label": "Month", "field": "month"},
            "y": {"label": "Accuracy", "field": "accuracy", "format": "percent"},
            "series": [{"name": names[k], "points": v} for k, v in pts.items()]}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="data/csmpa.db")
    ap.add_argument("--from", dest="start", default="2025-01")
    ap.add_argument("--out", default=None, help="write walk-forward.json chart here (e.g. web/data/eda)")
    args = ap.parse_args()
    tables = load_tables(sqlite3.connect(args.db))
    feats, elo = build_features(tables)
    df = walk_forward(feats, args.start, ctx=MapContext(tables, feats, elo))
    print(json.dumps({"development_replay": summarize(df) if len(df) else None}, indent=1))
    if args.out and len(df):
        Path(args.out, "walk-forward.json").write_text(json.dumps(chart(df), indent=1))


if __name__ == "__main__":
    main()
