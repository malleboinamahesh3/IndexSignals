"""11-Dec: which index strategies are the same trade? overlap on REAL prices (real_index_*.csv from real_index.py)
+ test of combining them: one position at a time per index (no duplicates), and 'consensus' (2+ agree)."""
import glob, os, sys, itertools
import pandas as pd, numpy as np
W = sys.argv[1] if len(sys.argv) > 1 else "."
T = []
for p in glob.glob(os.path.join(W, "real_index_*_*.csv")):
    if p.endswith("summary.csv"): continue
    t = pd.read_csv(p)
    if len(t): T.append(t)
T = pd.concat(T); T["key"] = T.strategy + "|" + T["index"]
WIN = 30                                                                      # minutes: same move if entries within 30 min
def overlap(a, b):
    A, B = T[T.key == a], T[T.key == b]
    if not len(A) or not len(B): return np.nan
    m = A.merge(B, on=["date", "direction"], suffixes=("", "_b"))
    hit = m[(m.entry_k_b - m.entry_k).abs() <= WIN][["date", "entry_k"]].drop_duplicates()
    return len(hit) / len(A) * 100
def portfolio(keys, sym):
    """union of keys on one index, but never two positions at once (first signal wins; others skipped while open)"""
    t = T[T.key.isin(keys) & (T["index"] == sym)].sort_values(["date", "entry_k"])
    rows = []; busy = (None, -1)
    for r in t.itertuples():
        if r.date == busy[0] and r.entry_k <= busy[1]: continue
        rows.append(r); busy = (r.date, r.exit_k)
    return pd.DataFrame(rows)
def consensus(keys, sym, need=2):
    t = T[T.key.isin(keys) & (T["index"] == sym)].sort_values(["date", "entry_k"])
    rows = []; busy = (None, -1)
    for r in t.itertuples():
        if r.date == busy[0] and r.entry_k <= busy[1]: continue
        same = t[(t.date == r.date) & (t.direction == r.direction) & (t.entry_k <= r.entry_k) & (t.entry_k >= r.entry_k - WIN)]
        if same.strategy.nunique() >= need: rows.append(r); busy = (r.date, r.exit_k)
    return pd.DataFrame(rows)
def stats(lab, t):
    if not len(t): print(f"{lab:60s} none"); return
    yr = t.groupby(t.date.str[:4]).rs.sum(); days = t.date.nunique()
    print(f"{lab:60s} {len(t):5d} trades  win {(t.rs > 0).mean() * 100:4.1f}%  avg ₹{t.rs.mean():5.0f}  total ₹{t.rs.sum():9,.0f}  "
          f"yrs+ {(yr > 0).sum()}/{len(yr)}  worst yr ₹{yr.min():8,.0f}  maxDD ₹{(t.rs.cumsum().cummax() - t.rs.cumsum()).max():8,.0f}")
if __name__ == "__main__":
    keys = sorted(T.key.unique())
    for sym in ("NIFTY", "SENSEX"):
        ks = [k for k in keys if k.endswith(sym)]
        M = pd.DataFrame({a.split("|")[0]: {b.split("|")[0]: overlap(a, b) for b in ks} for a in ks}).T
        print(f"\n=== {sym}: % of ROW strategy's trades that COLUMN strategy also took (same day, same side, within {WIN} min)")
        print(M.round(0).fillna(-1).astype(int).replace(-1, "").to_string())
    sel = {"NIFTY": ["N1", "N8", "A1", "N9", "N4", "N2R", "A5", "N6", "N5"], "SENSEX": ["N5", "A5"]}
    print("\n=== combining")
    for sym, ss in sel.items():
        ks = [f"{s}|{sym}" for s in ss]
        allt = T[T.key.isin(ks)]
        stats(f"{sym} all signals of {','.join(ss)} (duplicates allowed)", allt)
        stats(f"{sym} same, ONE position at a time", portfolio(ks, sym))
        stats(f"{sym} same, only when 2+ strategies agree", consensus(ks, sym))
        for s in ss: stats(f"   {s} alone", T[T.key == f"{s}|{sym}"])


def ranked(keys_ranked, sym, win=WIN):
    """keep the trade of the BEST-ranked strategy on each move: a trade is dropped if a higher-ranked strategy took the
    same side that day within `win` minutes (either way). Each strategy still takes its own trades one at a time."""
    kept = []
    taken = {}
    for k in keys_ranked:
        t = T[(T.key == k)].sort_values(["date", "entry_k"])
        for r in t.itertuples():
            clash = any(abs(e - r.entry_k) <= win for e in taken.get((r.date, r.direction), []))
            if clash: continue
            kept.append(r)
        for r in t.itertuples(): taken.setdefault((r.date, r.direction), []).append(r.entry_k)
    return pd.DataFrame(kept)


def confluence(sym, voters, specialists=(), need=2, max_pos=1, size_by_votes=False, win=WIN, cap=3):
    """Trade a voter's signal only when `need`+ DIFFERENT voters gave the same side within `win` minutes (this one
    included); specialists trade alone. At most `max_pos` positions open per index. Outcome = that signal's real trade."""
    t = T[(T["index"] == sym) & T.strategy.isin(list(voters) + list(specialists))].sort_values(["date", "entry_k"])
    rows = []; open_ = []; day = None
    for r in t.itertuples():
        if r.date != day: day = r.date; open_ = []; seen = []
        open_ = [x for x in open_ if x > r.entry_k]
        if r.strategy in voters: seen.append((r.entry_k, r.direction, r.strategy))
        if r.strategy in specialists: votes = 99
        else:
            votes = len({s for k, d, s in seen if d == r.direction and r.entry_k - k <= win})
            if votes < need: continue
        if len(open_) >= max_pos: continue
        lots = min(votes, cap) if size_by_votes and votes != 99 else 1
        rows.append(dict(date=r.date, entry_k=r.entry_k, strategy=r.strategy, direction=r.direction, votes=votes,
                         lots=lots, rs=r.rs * lots)); open_.append(r.exit_k)
    return pd.DataFrame(rows)
