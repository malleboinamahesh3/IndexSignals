"""Finest 'MACD' and 'MACD + Supertrend' strategies (their published rules) on 5 years of NIFTY/SENSEX minutes.
MACD(12,26,9) line/signal cross on N-minute candles; Supertrend(10,3) must agree for the +ST version. One trade at a time.
Option: ATM, nearest weekly expiry (next week on expiry day, as Finest did on 4-Dec), modelled premium.
Modes: follow = their stated rule (cross up -> CALL); fade = the opposite (what their fills looked like on 3/4-Dec).
Exits: sig = opposite cross or 15:15 | ours = -20% stop, trail +5/+2 | tight = -10% stop, trail +5/+2.
Run:  RESEARCH_DATA=<folder with F_live.pkl> python research/scripts/macd_study.py"""
import os, sys, pickle, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..', 'app'))
import numpy as np, pandas as pd
from indexsignals import optionmodel as OM
SP = os.environ.get('RESEARCH_DATA', 'research_data')
F = pickle.load(open(f'{SP}/F_live.pkl', 'rb'))
FIRST, LAST, EOD = 15, 345, 360          # entries 09:30-15:00, square-off 15:15


def ema(x, n): return pd.Series(x).ewm(span=n, adjust=False).mean().values


def supertrend(h, l, c, n=10, m=3.0):
    pc = np.r_[c[0], c[:-1]]; tr = np.maximum(h - l, np.maximum(abs(h - pc), abs(l - pc)))
    atr = pd.Series(tr).ewm(alpha=1 / n, adjust=False).mean().values
    hl = (h + l) / 2; ub = hl + m * atr; lb = hl - m * atr; fu = ub.copy(); fl = lb.copy(); d = np.ones(len(c))
    for i in range(1, len(c)):
        fu[i] = ub[i] if (ub[i] < fu[i-1] or c[i-1] > fu[i-1]) else fu[i-1]
        fl[i] = lb[i] if (lb[i] > fl[i-1] or c[i-1] < fl[i-1]) else fl[i-1]
        d[i] = 1 if c[i] > fu[i-1] else (-1 if c[i] < fl[i-1] else d[i-1])
    return d


def events(sym, tf, use_st):
    """dict day_index -> array(375) with +1/-1 at the minute the tf-candle closes with a MACD cross (ST-filtered)."""
    f = F[sym]; H, L, C, own = [], [], [], []
    for d in range(len(f.days)):
        o, h, l, c, _ = f.minute_data(d)
        if len(c) < 361: continue
        n = len(c) // tf
        for j in range(n):
            s = slice(j * tf, (j + 1) * tf); H.append(h[s].max()); L.append(l[s].min()); C.append(c[s][-1])
            own.append((d, (j + 1) * tf - 1))
    H, L, C = map(np.array, (H, L, C)); m = ema(C, 12) - ema(C, 26); sg = np.sign(m - ema(m, 9))
    st = supertrend(H, L, C) if use_st else sg
    out = {}
    for i in range(1, len(C)):
        if sg[i] != sg[i-1] and sg[i] != 0 and st[i] == sg[i]:
            d, k = own[i]; out.setdefault(d, np.zeros(375, int))[k] = int(sg[i])
    # opposite-cross exits use plain MACD flips (state), kept separately
    flip = {}
    for i in range(1, len(C)):
        if sg[i] != sg[i-1]:
            d, k = own[i]; flip.setdefault(d, np.zeros(375, int))[k] = int(sg[i])
    return out, flip


def run_pct(prem, stop, step, gap):
    e = prem[0] * 1.003; lvl = -stop; best = -1e9
    for j in range(1, len(prem)):
        v = (prem[j] * 0.997 - e) / e * 100
        if v <= lvl: return v / 100 * e, j
        best = max(best, v)
        if best >= step: lvl = max(lvl, np.floor(best / step) * step - gap)
    return prem[-1] * 0.997 - e, len(prem) - 1


def study(sym, tf, use_st, mode, exit_kind):
    f = F[sym]; ev, flip = events(sym, tf, use_st); rows = []
    for d, e in ev.items():
        if d < 30: continue
        o, h, l, c, _ = f.minute_data(d); day = pd.Timestamp(f.days[d])
        vx = f.vix_at(d, 15, f.vix0[d] if np.isfinite(f.vix0[d]) else 15); busy = -1
        fl = flip.get(d, np.zeros(375, int))
        for k in range(FIRST, LAST + 1):
            if k <= busy or e[k] == 0: continue
            call = (e[k] > 0) if mode == "follow" else (e[k] < 0)
            prem, _ = OM.premium_path(sym, day, k + 1, c[k + 1:EOD + 1], vx, call, "ATM", True, 0.5, 1.05)
            if len(prem) < 3: continue
            if exit_kind == "sig":
                opp = np.flatnonzero(fl[k + 1:EOD] == -e[k]); j = min(opp[0] + 1, len(prem) - 1) if len(opp) else len(prem) - 1
                pts = prem[j] * 0.997 - prem[0] * 1.003
            else:
                pts, j = run_pct(prem, 20 if exit_kind == "ours" else 10, 5, 2)
            busy = k + 1 + j
            rows.append((d, pts, pts / prem[0] * 100, pts * OM.LOT[sym] - 60, j))
    return pd.DataFrame(rows, columns=["d", "pts", "pct", "rs", "mins"])


def report(lab, r, nd):
    if len(r) < 30: print(f"{lab:44s} {len(r)} trades", flush=True); return
    sp = int(nd * 0.6); i, o = r[r.d < sp], r[r.d >= sp]
    print(f"{lab:44s} {len(r)/(nd-30):4.1f}/day hold {r.mins.median():3.0f}m win {(r.rs>0).mean()*100:5.1f}% "
          f"(old {(i.rs>0).mean()*100:4.1f}/recent {(o.rs>0).mean()*100:4.1f})  ₹/lot {r.rs.mean():5.0f} "
          f"(old {i.rs.mean():5.0f}/recent {o.rs.mean():5.0f})  avg {r.pct.mean():+5.2f}%", flush=True)


if __name__ == "__main__":
    syms = sys.argv[1:] or ["NIFTY", "SENSEX"]
    for sym in syms:
        nd = len(F[sym].days)
        for use_st in (False, True):
            for tf in (1, 3, 5):
                for mode in ("follow", "fade"):
                    for ex in ("sig", "ours", "tight"):
                        t = time.time(); r = study(sym, tf, use_st, mode, ex)
                        report(f"{sym} {'MACD+ST' if use_st else 'MACD   '} {tf}m {mode:6s} {ex:5s}", r, nd)
