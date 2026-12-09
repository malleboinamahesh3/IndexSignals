"""Real-price back-test: the app's own scalp strategies, traded on REAL option prices from the Dhan download.

Signals: the strategy classes from app/indexsignals/strategies/scalp.py run minute by minute on the 5-year index frames
(exactly what the live app would fire), one trade at a time per strategy and index.
Option: the ATM strike at the entry minute, nearest weekly expiry (Dhan rolling data: same-day on expiry day), followed as
a FIXED strike through the ATM+/-3 series. Entry at the next minute's OPEN + 0.3%; exits:
  stop / trailing stop: when the minute's LOW reaches the level -> sold at the level (or the open if it gapped below) - 0.3%
  target: when the minute's HIGH reaches it -> sold at the target - 0.3%;   15:15 -> sold at the close - 0.3%
  the trail level only uses highs of EARLIER minutes (no same-minute look-ahead). Rs 60 charges per trade.
Run:  python research/scripts/real_lab.py [SC3 SC7 ...]   (DHAN_DATA = folder with the combined *.csv.gz, RESEARCH_DATA = F_live.pkl)"""
import os, sys, pickle, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "app"))
import numpy as np, pandas as pd
from indexsignals.strategies import scalp as S
from indexsignals.strategies.base import trail_level

DH = os.environ.get("DHAN_DATA", "dhan_data/combined")
SP = os.environ.get("RESEARCH_DATA", "research_data")
LOT = {"NIFTY": 65, "SENSEX": 20}
POS = [-3, -2, -1, 0, 1, 2, 3]
COST = 0.003; CHARGES = 60; SQUARE_OFF = 360          # 15:15


def load(sym):
    """day -> {side: dict(o,h,l,c,k,oi,iv) arrays shape (7, 375)}"""
    out = {}
    for side in ("CALL", "PUT"):
        for i, p in enumerate(POS):
            name = f"{sym}_{side}_ATM{'' if p == 0 else ('+' if p > 0 else '-') + str(abs(p))}.csv.gz"
            if not os.path.exists(os.path.join(DH, name)):
                print(f"  (missing {name} - that strike column stays empty)", flush=True); continue
            d = pd.read_csv(os.path.join(DH, name))
            d["day"] = d.time.str[:10]; hh = d.time.str[11:13].astype(int); mm = d.time.str[14:16].astype(int)
            d["m"] = (hh * 60 + mm) - (9 * 60 + 15)
            d = d[(d.m >= 0) & (d.m < 375)]
            for day, g in d.groupby("day"):
                slot = out.setdefault(day, {}).setdefault(side, {f: np.full((7, 375), np.nan) for f in ("o", "h", "l", "c", "k", "oi", "iv")})
                m = g.m.values
                for f, col in (("o", "open"), ("h", "high"), ("l", "low"), ("c", "close"), ("k", "strike"), ("oi", "oi"), ("iv", "iv")):
                    slot[f][i, m] = g[col].values
    return out


def follow(day_data, side, m0):
    """fixed ATM strike from minute m0: arrays o,h,l,c for that strike (nan where it left the +/-3 window)"""
    x = day_data.get(side)
    if x is None or np.isnan(x["k"][3, m0]): return None
    K = x["k"][3, m0]; o, h, l, c = (np.full(375, np.nan) for _ in range(4))
    for j in range(m0, 375):
        hit = np.flatnonzero(x["k"][:, j] == K)
        if len(hit):
            i = hit[0]; o[j], h[j], l[j], c[j] = x["o"][i, j], x["h"][i, j], x["l"][i, j], x["c"][i, j]
    return K, o, h, l, c


def trade(o, h, l, c, m0, stop, target, ladder, step):
    """returns (pct, exit_minute, reason)"""
    e = (o[m0] if np.isfinite(o[m0]) else c[m0]) * (1 + COST); best = -1e9; last = m0
    for j in range(m0, min(SQUARE_OFF, 375)):
        if not np.isfinite(c[j]): break                                # strike left the window: out at last close
        lv = -stop if best < -1e8 else trail_level(best, stop, step, 2, ladder) if (ladder or step) else -stop
        px_lv = e * (1 + lv / 100)
        if l[j] <= px_lv:
            px = min(px_lv, o[j]) if j > m0 else px_lv
            return (px * (1 - COST) - e) / e * 100, j, "stop" if lv < 0 else "trail"
        if target is not None:
            tp = e * (1 + target / 100)
            if h[j] >= tp: return (tp * (1 - COST) - e) / e * 100, j, "target"
        best = max(best, (h[j] - e) / e * 100); last = j
    return (c[last] * (1 - COST) - e) / e * 100, last, "15:15"


def run(sid, sym, F, D):
    st = getattr(S, sid)(); f = F[sym]; rows = []
    stop, step, gap = st.exits[sym] if sym in st.exits else st.exits["NIFTY"]
    target = getattr(st, "premium_target", None); ladder = getattr(st, "trail_ladder", None)
    for d in range(30, len(f.days)):
        day = str(f.days[d])[:10]
        if day not in D: continue
        o_, h_, l_, c_, _ = f.minute_data(d)
        if len(c_) < 361: continue
        busy = -1
        for k in range(st.first_min, min(st.last_min, 345) + 1):
            if k <= busy: continue
            sig = st.minute_entries(f, d, k)
            if not sig: continue
            s = sig[0].direction; m0 = k + 1
            fl = follow(D[day], "CALL" if s > 0 else "PUT", m0)
            if fl is None: continue
            K, o, h, l, c = fl
            pct, j, why = trade(o, h, l, c, m0, stop, target, ladder, step)
            entry = (o[m0] if np.isfinite(o[m0]) else c[m0])
            rows.append(dict(sid=sid, sym=sym, day=day, k=k, s=s, K=K, entry=entry, pct=pct, mins=j - m0, why=why,
                             rs=pct / 100 * entry * (1 + COST) * LOT[sym] - CHARGES))
            busy = j
    return pd.DataFrame(rows)


def summary(t, label=""):
    if not len(t): return f"{label:28s} no trades"
    days = t.day.nunique(); sp = t.day.sort_values().iloc[int(len(t) * 0.6)] if len(t) > 10 else t.day.max()
    a, b = t[t.day < sp], t[t.day >= sp]
    yrs = t.groupby(t.day.str[:4]).rs.mean()
    return (f"{label:28s} {len(t):5d} trades {len(t)/max(days,1):4.2f}/day  win {(t.rs>0).mean()*100:5.1f}% "
            f"(old {(a.rs>0).mean()*100:4.1f} / new {(b.rs>0).mean()*100:4.1f})  Rs/trade {t.rs.mean():6.0f} "
            f"(old {a.rs.mean():5.0f} / new {b.rs.mean():5.0f})  total Rs {t.rs.sum():9,.0f}  years+ {(yrs>0).sum()}/{len(yrs)}  "
            f"hold {t.mins.median():.0f}m")


if __name__ == "__main__":
    sids = sys.argv[1:] or ["SC3", "SC3V", "SC3T", "SC4", "SC4T", "SC7", "SC7M", "SC8", "SC1", "SC2", "SC5", "SC6"]
    F = pickle.load(open(f"{SP}/F_live.pkl", "rb"))
    out = os.environ.get("OUT", "real_trades")
    os.makedirs(out, exist_ok=True)
    for sym in ("NIFTY", "SENSEX"):
        t0 = time.time(); D = load(sym); print(f"[{sym}] real option data: {len(D)} days loaded in {time.time()-t0:.0f}s", flush=True)
        for sid in sids:
            t0 = time.time(); t = run(sid, sym, F, D); t.to_csv(f"{out}/{sym}_{sid}.csv", index=False)
            print(summary(t, f"{sym} {sid}") + f"  [{time.time()-t0:.0f}s]", flush=True)
