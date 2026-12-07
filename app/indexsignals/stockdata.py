"""F&O stock universe and 1-minute history (5 years), stored compressed per stock.

    python -m indexsignals stockhistory [years]      (default 5; resumes where it stopped)

Files (Documents\\IndexSignals\\stocks):
    universe.csv          symbol, NSE token, lot size, strike step (today's F&O list)
    <SYMBOL>.npz          t (minutes since 1970, IST), o h l c (float32), v (float64)
    days/<SYMBOL>.csv     daily candles (official close, for previous-day levels and ATR)
"""
import csv
import os
import time
from datetime import datetime, timedelta

import numpy as np

from . import config

DIR = os.path.join(config.ROOT, "stocks")
EPOCH = datetime(1970, 1, 1)


def universe(kite):
    """Today's F&O stocks with their NSE equity token, lot size and strike step."""
    nfo = kite.instruments("NFO")
    names, lots, strikes = set(), {}, {}
    for r in nfo:
        if r.get("segment") == "NFO-FUT" and r.get("instrument_type") == "FUT":
            n = r["name"]
            if n in ("NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY", "NIFTYNXT50"): continue
            names.add(n); lots[n] = int(float(r["lot_size"]))
        elif r.get("segment") == "NFO-OPT" and r.get("name"):
            strikes.setdefault((r["name"], r["expiry"]), set()).add(float(r["strike"]))
    steps = {}
    for (n, e), ks in strikes.items():
        ks = sorted(ks)
        if len(ks) > 3:
            d = np.diff(ks); st = float(np.median(d))
            steps[n] = min(steps.get(n, st), st)
    eq = {r["tradingsymbol"]: int(r["instrument_token"]) for r in kite.instruments("NSE") if r.get("segment") == "NSE"}
    out = []
    for n in sorted(names):
        if n in eq:
            out.append({"symbol": n, "token": eq[n], "lot": lots[n], "step": steps.get(n, "")})
    return out


def save_universe(rows):
    os.makedirs(DIR, exist_ok=True)
    with open(os.path.join(DIR, "universe.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["symbol", "token", "lot", "step"]); w.writeheader(); w.writerows(rows)


def load_universe():
    p = os.path.join(DIR, "universe.csv")
    if not os.path.exists(p): return []
    with open(p, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _path(sym): return os.path.join(DIR, f"{sym}.npz")


def load(sym):
    p = _path(sym)
    if not os.path.exists(p): return None
    z = np.load(p)
    return {k: z[k] for k in z.files}


def _save(sym, d):
    tmp = _path(sym) + ".tmp.npz"
    np.savez_compressed(tmp, **d)
    os.replace(tmp, _path(sym))


def _rows_to_arrays(rows):
    t = np.array([int((r[0] - EPOCH).total_seconds() // 60) for r in rows], np.int64)
    a = np.array([r[1:6] for r in rows], float) if rows else np.zeros((0, 5))
    return {"t": t, "o": a[:, 0].astype(np.float32), "h": a[:, 1].astype(np.float32), "l": a[:, 2].astype(np.float32),
            "c": a[:, 3].astype(np.float32), "v": a[:, 4]}


def _merge(old, new):
    if old is None or len(old["t"]) == 0: return new
    if len(new["t"]) == 0: return old
    keep = old["t"] < new["t"][0]
    return {k: np.concatenate([old[k][keep], new[k]]) for k in new}


def download(kite, years=5, log=print):
    os.makedirs(os.path.join(DIR, "days"), exist_ok=True)
    log("Reading today's F&O stock list...")
    uni = universe(kite); save_universe(uni)
    log(f"{len(uni)} F&O stocks. Downloading {years} years of 1-minute candles (resumes if stopped).")
    now = config.now_ist().replace(tzinfo=None)
    start_all = (now - timedelta(days=365 * years)).replace(hour=9, minute=0, second=0, microsecond=0)
    t0 = time.time(); calls = 0
    for i, u in enumerate(uni, 1):
        sym, tok = u["symbol"], int(u["token"])
        try:
            # daily candles (one call per ~2000 days)
            rows, s = [], start_all - timedelta(days=60)
            while s < now:
                e = min(now, s + timedelta(days=1900))
                rows += kite.historical(tok, "day", s, e); calls += 1; s = e + timedelta(days=1)
            with open(os.path.join(DIR, "days", f"{sym}.csv"), "w", newline="") as f:
                w = csv.writer(f); w.writerow(["date", "o", "h", "l", "c", "v"])
                for r in rows: w.writerow([r[0].strftime("%Y-%m-%d"), r[1], r[2], r[3], r[4], r[5]])
            # minute candles in 59-day chunks, from where the file ends
            old = load(sym)
            s = start_all if old is None or len(old["t"]) == 0 else EPOCH + timedelta(minutes=int(old["t"][-1]) + 1)
            new_rows = []
            while s < now:
                e = min(now, s + timedelta(days=59))
                new_rows += kite.historical(tok, "minute", s, e); calls += 1
                s = e + timedelta(seconds=1)
            if new_rows:
                _save(sym, _merge(old, _rows_to_arrays(new_rows)))
            el = time.time() - t0
            log(f"  [{i}/{len(uni)}] {sym}: {len(new_rows):,} new candles · {calls} calls · {el / 60:.1f} min, about {el / i * (len(uni) - i) / 60:.0f} min left")
        except Exception as ex:
            log(f"  [{i}/{len(uni)}] {sym}: failed ({ex}); run again later to fill it")
    log(f"Done in {(time.time() - t0) / 60:.0f} minutes. Data folder: {DIR}")


# ---------------------------------------------------------------- daily use
OPEN_M = 9 * 60 + 15
NCOL = 375


def day_matrix(z, days_back=25):
    """Last `days_back` full days of one stock as (dates, c[days,375], h, l, cumvol) from its npz arrays."""
    t = z["t"]; d = t // 1440; m = t % 1440 - OPEN_M
    ok = (m >= 0) & (m < NCOL)
    ud = np.unique(d[ok])[-days_back:]
    out = {k: np.full((len(ud), NCOL), np.nan) for k in ("c", "h", "l", "v")}
    pos = {x: i for i, x in enumerate(ud)}
    sel = ok & np.isin(d, ud)
    di = np.array([pos[x] for x in d[sel]]); mi = m[sel]
    for k in ("c", "h", "l"):
        out[k][di, mi] = z[k][sel]
    out["v"][di, mi] = z["v"][sel]
    v = np.nan_to_num(out["v"])
    return ud, out["c"], out["h"], out["l"], np.cumsum(v, axis=1)


def profile(sym, days=20):
    """Prior-day levels and the usual cumulative volume at each minute (average of the last `days` days)."""
    z = load(sym)
    if z is None or len(z["t"]) == 0: return None
    ud, c, h, l, cv = day_matrix(z, days + 1)
    if len(ud) < 5: return None
    cols = np.arange(NCOL)
    last = np.array([np.nanmax(np.where(np.isfinite(r), cols, -1)) for r in c])
    closes = np.array([r[i] if i >= 0 else np.nan for r, i in zip(c, last)])
    dh, dl = np.nanmax(h, axis=1), np.nanmin(l, axis=1)
    pc = np.r_[np.nan, closes[:-1]]
    tr = np.fmax(dh - dl, np.fmax(np.abs(dh - pc), np.abs(dl - pc)))
    # usual cumulative volume: carry each day's last value forward over minutes after its last candle
    cvf = cv.copy()
    for i, k in enumerate(last):
        if k >= 0: cvf[i, k + 1:] = cvf[i, k]
    return {"day": int(ud[-1]), "prev_close": float(closes[-1]), "prev_high": float(dh[-1]), "prev_low": float(dl[-1]),
            "atr_pct": float(np.nanmean(tr[-20:]) / closes[-1] * 100), "vol_profile": np.nanmean(cvf[-days:], axis=0)}


def levels(sym, before_day=None):
    """Daily levels known before today (for the swing-context stock strategies S-WLP / S-BNC), from the 1-minute file:
    yesterday's close/high/low and change, 20-day low/high (incl. yesterday), 20-day low as it stood yesterday,
    50/200-day average close (own trading days; 200-day needs >= 160 days)."""
    z = load(sym)
    if z is None or len(z["t"]) == 0: return None
    t = z["t"]; m = t % 1440 - OPEN_M; ok = (m >= 0) & (m < NCOL)
    d = (t // 1440)[ok]
    if before_day is not None:
        keep = d < before_day; d = d[keep]
    else:
        keep = slice(None)
    c, h, l = z["c"][ok][keep], z["h"][ok][keep], z["l"][ok][keep]
    if len(d) == 0: return None
    ud, start = np.unique(d, return_index=True)
    ends = np.r_[start[1:], len(d)] - 1
    C, H, L = c[ends].astype(float), np.maximum.reduceat(h, start).astype(float), np.minimum.reduceat(l, start).astype(float)
    n = len(C)
    if n < 22: return None
    out = {"day": int(ud[-1]), "close": C[-1], "high": H[-1], "low": L[-1],
           "chg": (C[-1] / C[-2] - 1) * 100, "up": bool(C[-1] > C[-2]),
           "lo20": float(L[-20:].min()), "hi20": float(H[-20:].max()), "lo20_y": float(L[-21:-1].min()),
           "sma50": float(C[-50:].mean()) if n >= 40 else None, "sma200": float(C[-200:].mean()) if n >= 160 else None}
    out["downtrend"] = bool(out["sma50"] and out["sma200"] and C[-1] < out["sma50"] < out["sma200"])
    out["uptrend"] = bool(out["sma50"] and out["sma200"] and C[-1] > out["sma50"] > out["sma200"])
    return out


def topup(kite, log=print):
    """Bring every stock's 1-minute history up to yesterday (a few calls per stock; run at start-up)."""
    uni = load_universe()
    now = config.now_ist().replace(tzinfo=None)
    y = now.replace(hour=0, minute=0, second=0, microsecond=0)
    n = 0
    for u in uni:
        sym, tok = u["symbol"], int(u["token"])
        old = load(sym)
        s = (y - timedelta(days=40)) if old is None or len(old["t"]) == 0 else EPOCH + timedelta(minutes=int(old["t"][-1]) + 1)
        if s >= y - timedelta(minutes=1): continue
        try:
            rows = []
            while s < y:
                e = min(y - timedelta(seconds=1), s + timedelta(days=59))
                rows += kite.historical(tok, "minute", s, e); s = e + timedelta(seconds=1)
            if rows:
                _save(sym, _merge(old, _rows_to_arrays(rows))); n += 1
        except Exception as ex:
            log(f"  [stocks] {sym}: history top-up failed ({ex})")
    return n


def breadth_history(log=None):
    """% of F&O stocks above the previous day's close at each minute, for every stored day: {date: array[375]}.
    Cached in stocks/breadth.npz; rebuilt when stock files are newer."""
    cache = os.path.join(DIR, "breadth.npz")
    uni = load_universe()
    files = [_path(u["symbol"]) for u in uni if os.path.exists(_path(u["symbol"]))]
    if not files: return {}
    newest = max(os.path.getmtime(f) for f in files)
    if os.path.exists(cache) and os.path.getmtime(cache) >= newest:
        z = np.load(cache); return {int(d): z["b"][i] for i, d in enumerate(z["d"])}
    up, tot = {}, {}
    for f in files:
        z = np.load(f); t = z["t"]; d = t // 1440; m = t % 1440 - OPEN_M
        ok = (m >= 0) & (m < NCOL)
        d, m, c = d[ok], m[ok], z["c"][ok]
        ud, start = np.unique(d, return_index=True)
        prev = None
        for j, day in enumerate(ud):
            a = start[j]; b = start[j + 1] if j + 1 < len(ud) else len(d)
            row = np.full(NCOL, np.nan); row[m[a:b]] = c[a:b]
            row = _ffill(row)
            if prev is not None:
                u = up.setdefault(int(day), np.zeros(NCOL)); n = tot.setdefault(int(day), np.zeros(NCOL))
                v = np.isfinite(row)
                u[v] += row[v] > prev; n[v] += 1
            last = row[np.isfinite(row)]
            prev = last[-1] if len(last) else prev
    ds = np.array(sorted(up))
    b = np.array([up[x] / np.maximum(tot[x], 1) * 100 for x in ds])
    np.savez_compressed(cache, d=ds, b=b)
    return {int(x): b[i] for i, x in enumerate(ds)}


def _ffill(a):
    idx = np.where(np.isfinite(a), np.arange(len(a)), 0)
    np.maximum.accumulate(idx, out=idx)
    return a[idx]
