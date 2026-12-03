"""Explore point-in-time role features inside the historical selection folds."""
import argparse
import sqlite3
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from csmpa.features.build import build_features, load_tables
from csmpa.model.protocol import DEVELOPMENT_END
from csmpa.model.selection import nested_walk_forward, print_report
from csmpa.model.train import MODEL_FEATURES


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("db")
    args = parser.parse_args()
    tables = load_tables(sqlite3.connect(args.db))
    observations = tables["roles"].scraped_at.dropna()
    if observations.empty:
        print("No timestamped role observations.")
        return
    feats, _ = build_features(tables)
    # Even the start of the inner validation period must have role observations.
    first_month = (pd.Timestamp(int(observations.min()), unit="s", tz="UTC")
                   + pd.DateOffset(months=4)).strftime("%Y-%m")
    eligible = feats[(feats.ts >= observations.min()) & (feats.ts < DEVELOPMENT_END)]
    role = ["awp_skill_diff", "rifle_skill_diff", "top_rifler_diff"]
    designs = {"base": MODEL_FEATURES, "add_roles": [*MODEL_FEATURES, *role],
               "replace_depth": [f for f in MODEL_FEATURES if f != "depth_diff"] + role}
    print_report(nested_walk_forward(eligible, designs, first_month))


if __name__ == "__main__":
    main()
