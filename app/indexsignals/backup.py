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


DATA_DIRS = ("records/", "research/finest/")          # always this PC's (daily records, Finest order lists)


def _has_conflict_marks(path):
    try:
        with open(os.path.join(config.ROOT, path), encoding="utf-8", errors="ignore") as f:
            return any(l.startswith(("<<<<<<< ", ">>>>>>> ")) for l in f)
    except OSError:
        return False


def _repair():
    """Undo a half-finished git operation (e.g. a stopped 'pull --rebase') WITHOUT touching any file on disk."""
    g = os.path.join(config.ROOT, ".git")
    if os.path.isdir(os.path.join(g, "rebase-merge")) or os.path.isdir(os.path.join(g, "rebase-apply")):
        _git("rebase", "--quit"); print("Repaired: an unfinished sync from earlier was cleared (files kept).")
    if os.path.exists(os.path.join(g, "MERGE_HEAD")):
        _git("merge", "--quit")
    if _git("symbolic-ref", "-q", "HEAD").returncode != 0:          # detached HEAD -> back on main, files untouched
        _git("checkout", "-B", "main")


def _sync():
    """Make this folder = GitHub + this PC's own changes, then commit. Rules per changed file:
    records / Finest lists / new files -> this PC's copy is kept; a code file changed here AFTER GitHub's last change to it
    -> kept (pushed); otherwise GitHub's copy is newer -> it replaces the old copy here (that is how updates arrive).
    Files with merge-conflict marks are never committed. Returns (ok, message)."""
    _repair()
    f = _git("fetch", "origin")
    if f.returncode != 0: return False, f"fetch failed: {(f.stderr or f.stdout).strip()[:300]}"
    _git("reset", "--mixed", "origin/main")                         # branch + index = GitHub; files on disk unchanged
    st = _git("status", "--porcelain", "-z", "--untracked-files=all").stdout
    add, take, skipped = [], [], []
    for e in [x for x in st.split("\0") if x]:
        code, path = e[:2], e[3:]
        if code == "??" or path.startswith(DATA_DIRS):
            if code[1] == "D": take.append(path); continue                # deleted here -> keep GitHub's copy
            if _has_conflict_marks(path) and not path.startswith(DATA_DIRS): skipped.append(path); continue
            add.append(path); continue
        if code[1] == "D":                                         # missing here -> restore GitHub's copy
            take.append(path); continue
        try:
            local_t = os.path.getmtime(os.path.join(config.ROOT, path))
        except OSError:
            take.append(path); continue
        ct = _git("log", "-1", "--format=%ct", "origin/main", "--", path).stdout.strip()
        remote_t = int(ct) if ct.isdigit() else 0
        if local_t > remote_t + 60 and not _has_conflict_marks(path):
            add.append(path)                                       # edited on this PC after GitHub's version
        else:
            take.append(path)                                      # GitHub's copy is newer (or this one is broken)
    for i in range(0, len(take), 50):
        _git("checkout", "origin/main", "--", *take[i:i + 50])
    for i in range(0, len(add), 50):
        _git("add", "-A", "--", *add[i:i + 50])
    if take: print(f"Updated from GitHub: {len(take)} file(s)" + (f" (e.g. {take[0]})" if take else ""))
    if skipped: print(f"Not uploaded (merge marks inside, GitHub copy kept): {', '.join(skipped)}")
    for pth in skipped:
        if _git("cat-file", "-e", f"origin/main:{pth}").returncode == 0:
            _git("checkout", "origin/main", "--", pth)
    return True, ""


def run(day=None, push=False):
    day = day or config.now_ist().strftime("%Y-%m-%d")
    if not os.path.exists(config.DB_PATH):
        print("No database yet - nothing to back up."); return False
    out, files = export_day(day)
    print(f"Backup: {len(files)} files for {day} in {out}")
    if not push: return True
    if not is_repo():
        print("Not pushed: this folder is not a git clone or Git is not installed (see README.md)."); return False
    for attempt in range(3):
        ok, msg = _sync()
        if not ok: print(f"Push failed: {msg}"); return False
        r = _git("commit", "-m", f"Daily backup {day}")
        if r.returncode != 0 and "nothing to commit" not in (r.stdout + r.stderr) and "nothing added" not in (r.stdout + r.stderr):
            print(f"Commit failed: {(r.stderr or r.stdout).strip()[:300]}"); return False
        p = _git("push", "origin", "HEAD:main")
        if p.returncode == 0:
            print("Pushed to GitHub." if "Everything up-to-date" not in p.stderr else "Nothing new to push - GitHub is up to date.")
            return True
        if "rejected" not in (p.stderr + p.stdout) and "fetch first" not in (p.stderr + p.stdout):
            break                                                  # not a 'GitHub moved on' problem: report it
    print(f"Push failed: {(p.stderr or p.stdout).strip()[:300]}"); return False
