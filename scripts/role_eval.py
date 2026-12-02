import sqlite3, sys
import numpy as np, pandas as pd
sys.path.insert(0, str(__import__('pathlib').Path(__file__).resolve().parents[1]))
from sklearn.metrics import log_loss
from csmpa.features.build import build_features, load_tables
import csmpa.model.train as tr
import csmpa.model.map_model as mm
from csmpa.model.walk_forward import walk_forward
db = sys.argv[1]
tables = load_tables(sqlite3.connect(db))
print('roles', len(tables['roles']), int(tables['roles'].awp.sum()) if len(tables['roles']) else 0)
feats, elo = build_features(tables)
s = feats[(feats.is_s_tier==1)&feats.y.notna()&(feats.ts>1735689600)]
print('S-tier matches since 2025 with both AWPers known:', (s.has_awper_diff==0).mean().round(3), 'share where exactly one side has AWPer', (s.has_awper_diff!=0).mean().round(3))
print(s[['awp_skill_diff','rifle_skill_diff','top_rifler_diff','depth_diff']].corr().round(2))
ROLE = ['awp_skill_diff','rifle_skill_diff','top_rifler_diff']
base_mf, base_map = list(tr.MODEL_FEATURES), list(mm.MATCH_FEATURES)
variants = {
  'baseline': (base_mf, base_map),
  '+roles (add)': (base_mf+ROLE, base_map+ROLE),
  'roles replace depth/rating': ([f for f in base_mf if f not in ('depth_diff','player_rating_diff')]+ROLE+['player_rating_diff'],
                                  [f for f in base_map if f not in ('depth_diff',)]+ROLE),
}
res = {}
for name,(mf,mapf) in variants.items():
    tr.MODEL_FEATURES[:] = mf
    mm.MATCH_FEATURES[:] = mapf; mm.MAP_FEATURES[:] = ['elo_diff','map_offset_diff','map_record_diff','pick', *mapf]
    ctx = mm.MapContext(tables, feats, elo)
    import csmpa.model.walk_forward as wfm
    wfm.MODEL_FEATURES = tr.MODEL_FEATURES
    wf = walk_forward(feats, '2025-01', ctx=ctx)
    for per, sel in (('VAL2025', wf.month<'2026'), ('TEST2026', wf.month>='2026')):
        x = wf[sel]; y = x.y.to_numpy()
        for k in ('p_match','p_map','p_model'):
            p = np.clip(x[k].to_numpy(),1e-6,1-1e-6)
            print(f'{name:28s} {per} {k:8s} n={len(y)} acc={((p>0.5)==(y==1)).mean():.4f} ll={log_loss(y,p):.4f}', flush=True)
