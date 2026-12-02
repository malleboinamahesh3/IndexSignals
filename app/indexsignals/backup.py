"""Daily backup of everything that cannot be downloaded again: alerts, trades, test results and recordings.

    python -m indexsignals backup [--push]

Writes small CSV files under records\\ (one folder per day) and, with --push, commits EVERYTHING that changed in
this folder (code too; .gitignore keeps keys, databases and big data out) and pushes it to the GitHub repository
this folder is linked to (needs Git installed and signed in). Runs by itself after
market close when settings.json has {"backup": {"auto_push": true}} (the default when the folder is a git repo).
Market history (index and stock candles) is not copied - it can always be downloaded from Kite again.
"""
import gzip
import os
import shutil
import sqlite3
import subprocess

import pandas as pd

from . import config

TABLES = {   # table -> column that holds the date
    "trades": "day", "budget": "day", "fibtest": "day", "stock_trades": "day",
    "events": "ts", "stock_breadth": "day",
}


def export_day(day):
    out = os.path.join(config.ROOT, "records", day[:4], day)
    os.makedirs(out, exist_ok=True)
    con = sqlite3.connect(config.DB_PATH, timeout=10)
    names = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    written = []
    for t, col in TABLES.items():
        if t not in names: continue
        df = pd.read_sql(f"SELECT * FROM {t} WHERE substr({col}, 1, 10) = ?", con, params=(day,))
        if t == "events" and "text" in df:
            df["text"] = df["text"].str.replace(r"</?(?:b|i|u|s|code|pre|a)(?: [^>]*)?>", "", regex=True)
        if len(df):
            p = os.path.join(out, f"{t}.csv"); df.to_csv(p, index=False); written.append(p)
    if "stock_bars" in names:     # the stock recorder: ~80k rows a day, kept compressed
        df = pd.read_sql("SELECT * FROM stock_bars WHERE day = ?", con, params=(day,))
        if len(df):
            p = os.path.join(out, "stock_bars.csv.gz")
            data = df.to_csv(index=False).encode("utf-8")
            with open(p, "wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0, filename="") as f:
                f.write(data)                 # fixed timestamp: same day -> same file -> no empty commits
            written.append(p)
    con.close()
    for rep in os.listdir(config.REPORTS) if os.path.isdir(config.REPORTS) else []:
        if day.replace("-", "") in rep or day in rep:
            shutil.copy2(os.path.join(config.REPORTS, rep), out); written.append(os.path.join(out, rep))
    return out, written


def _git(*args):
    return subprocess.run(["git", *args], cwd=config.ROOT, capture_output=True, text=True, timeout=300)


def is_repo():
    return os.path.isdir(os.path.join(config.ROOT, ".git")) and shutil.which("git") is not None


def run(day=None, push=False):
    day = day or config.now_ist().strftime("%Y-%m-%d")
    if not os.path.exists(config.DB_PATH):
        print("No database yet - nothing to back up."); return False
    out, files = export_day(day)
    print(f"Backup: {len(files)} files for {day} in {out}")
    if not push: return True
    if not is_repo():
        print("Not pushed: this folder is not a git clone or Git is not installed (see README.md)."); return False
    _git("add", "-A")                       # records + any code/setting changes; .gitignore keeps secrets out
    r = _git("commit", "-m", f"Daily backup {day}")
    if r.returncode != 0 and "nothing to commit" not in (r.stdout + r.stderr):
        print(f"Commit failed: {(r.stderr or r.stdout).strip()[:300]}"); return False
    p = _git("push")
    if p.returncode != 0:                   # GitHub has newer commits (edited elsewhere): take them, then push again
        _git("pull", "--rebase", "--autostash")
        p = _git("push")
    if p.returncode == 0:
        print("Pushed to GitHub." if "Everything up-to-date" not in p.stderr else "Nothing new to push."); return True
    print(f"Push failed: {(p.stderr or p.stdout).strip()[:300]}"); return False
