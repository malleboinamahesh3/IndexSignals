"""Backup/sync tests with throw-away git repos (no GitHub needed).
Recreates the 04-Dec jam: a 'pull --rebase' stopped on a conflict, then a commit on the detached HEAD.
Run:  python research/dev-tests/test_backup_sync.py"""
import os, subprocess, sys, tempfile, time, sqlite3
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "app"))


def check(name, ok, info=""):
    print(f"{'PASS' if ok else 'FAIL'}  {name}  {info}")
    if not ok: check.failed += 1
check.failed = 0

T = tempfile.mkdtemp()
def g(cwd, *a):
    r = subprocess.run(["git", *a], cwd=cwd, capture_output=True, text=True)
    return r
def w(path, text, mtime=None):
    os.makedirs(os.path.dirname(path), exist_ok=True); open(path, "w").write(text)
    if mtime: os.utime(path, (mtime, mtime))
for k, v in (("user.name", "t"), ("user.email", "t@t")): os.environ[f"GIT_{'AUTHOR' if 0 else 'COMMITTER'}_NAME"] = "t"
env_cfg = ["-c", "user.name=t", "-c", "user.email=t@t"]

origin = os.path.join(T, "origin.git"); g(T, "init", "--bare", "-b", "main", origin)
ws = os.path.join(T, "ws"); g(T, "clone", origin, ws)
w(f"{ws}/app/code.py", "v1\n"); w(f"{ws}/research/scripts/study.py", "A\nB\nC\n"); w(f"{ws}/README.md", "r\n")
g(ws, *env_cfg, "add", "-A"); g(ws, *env_cfg, "commit", "-m", "init"); g(ws, "push", "origin", "HEAD:main")
lap = os.path.join(T, "lap"); g(T, "clone", origin, lap)
for k, v in (("user.name", "lap"), ("user.email", "lap@x")): g(lap, "config", k, v)

# laptop edits study.py (backup 1 commits it), workspace edits the same lines and pushes -> conflict on pull --rebase
w(f"{lap}/research/scripts/study.py", "A\nLAPTOP\nC\n"); w(f"{lap}/records/2026/2026-12-04/trades.csv", "x\n")
g(lap, "add", "-A"); g(lap, "commit", "-m", "Daily backup 2026-12-04")
w(f"{ws}/research/scripts/study.py", "A\nWORKSPACE\nC\n"); w(f"{ws}/app/code.py", "v2\n")
g(ws, *env_cfg, "commit", "-am", "ws change"); g(ws, "push", "origin", "HEAD:main")
g(lap, "pull", "--rebase", "--autostash")                          # stops on the conflict
check("setup: rebase stopped on conflict", os.path.isdir(f"{lap}/.git/rebase-merge"))
g(lap, "add", "-A"); g(lap, "commit", "-m", "Daily backup 2026-12-04")   # what Backup-Now did tonight -> detached HEAD
check("setup: detached HEAD", g(lap, "symbolic-ref", "-q", "HEAD").returncode != 0)
# workspace wrote newer code to the laptop folder (as I do), then pushed it
time.sleep(1.1)
w(f"{ws}/app/code.py", "v3\n"); w(f"{lap}/app/code.py", "v3\n")
w(f"{ws}/app/new_module.py", "n\n"); w(f"{lap}/app/new_module.py", "n\n")
g(ws, *env_cfg, "add", "-A"); g(ws, *env_cfg, "commit", "-m", "v3"); g(ws, "push", "origin", "HEAD:main")
w(f"{lap}/records/2026/2026-12-04/events.csv", "e\n")             # tonight's export

from indexsignals import config, backup
config.ROOT = lap; config.DB_PATH = os.path.join(lap, "x.db"); sqlite3.connect(config.DB_PATH).close()
backup.export_day = lambda day: (os.path.join(lap, "records"), [])
ok = backup.run("2026-12-04", push=True)
g(ws, "pull")
check("T1 push succeeded", ok)
check("T2 rebase state cleared, back on main", not os.path.isdir(f"{lap}/.git/rebase-merge") and g(lap, "symbolic-ref", "HEAD").stdout.strip() == "refs/heads/main")
check("T3 records reached GitHub", os.path.exists(f"{ws}/records/2026/2026-12-04/events.csv") and os.path.exists(f"{ws}/records/2026/2026-12-04/trades.csv"))
st = open(f"{ws}/research/scripts/study.py").read()
check("T4 conflict-marked file NOT pushed; GitHub's copy kept", "<<<<<<<" not in st and "WORKSPACE" in st, repr(st))
check("T5 laptop file repaired to GitHub's copy", "<<<<<<<" not in open(f"{lap}/research/scripts/study.py").read())
check("T6 code = latest (v3), new module present", open(f"{ws}/app/code.py").read() == "v3\n" and os.path.exists(f"{ws}/app/new_module.py"))

# T7: GitHub gets a newer code file the laptop doesn't have yet -> backup brings it down, doesn't revert it
time.sleep(1.1); w(f"{ws}/app/code.py", "v4\n"); g(ws, *env_cfg, "commit", "-am", "v4"); g(ws, "push", "origin", "HEAD:main")
old = time.time() - 3600; os.utime(f"{lap}/app/code.py", (old, old))
ok = backup.run("2026-12-05", push=True); g(ws, "pull")
check("T7 newer GitHub code arrives on the laptop, not reverted", ok and open(f"{lap}/app/code.py").read() == "v4\n"
      and open(f"{ws}/app/code.py").read() == "v4\n")
# T8: a real edit made on the laptop (newer than GitHub) is pushed
time.sleep(1.1); w(f"{lap}/README.md", "edited on laptop\n", mtime=time.time() + 120)
ok = backup.run("2026-12-05", push=True); g(ws, "pull")
check("T8 laptop edit pushed", ok and open(f"{ws}/README.md").read() == "edited on laptop\n")
# T9: nothing changed -> no error
ok = backup.run("2026-12-05", push=True)
check("T9 nothing new -> still OK", ok)

print(f"\n{'ALL PASSED' if not check.failed else str(check.failed) + ' FAILED'}")
sys.exit(1 if check.failed else 0)
