"""Usage:  python -m indexsignals check   - Phase 1 indicator check (compare with the Kite chart)
        python -m indexsignals watch   - live: prints every closed 5-min candle with indicators
        python -m indexsignals backtest [years] - replays every strategy on Kite history
        python -m indexsignals run      - the live alert engine (start before 09:15)
        python -m indexsignals telegram - connect a Telegram bot"""
import sys


def watch():
    import numpy as np
    from . import config, indicators as I
    from .auth import get_client
    from .market import Market
    config.ensure_folders()
    mk = Market(get_client())
    print("Loading 1-minute history...")
    mk.warmup()

    def show(sym, n, t):
        if n != 5: return
        b = mk.bars(sym, 5); c = b.c.to_numpy(float); h = b.h.to_numpy(float); l = b.l.to_numpy(float)
        up, line = I.supertrend(h, l, c, 10, 3.0); r = I.rsi(c, 14)
        print(f"{t:%H:%M} {sym:6s} close {c[-1]:,.2f}  EMA9 {I.ema(c, 9)[-1]:,.2f}  EMA20 {I.ema(c, 20)[-1]:,.2f}  "
              f"RSI {r[-1]:.2f}  ST(10,3) {line[-1]:,.2f} {'UP' if up[-1] else 'DN'}", flush=True)

    mk.on_candle(show)
    print("Watching (Ctrl+C to stop). A line appears after every closed 5-minute candle.")
    mk.run()


class _Tee:
    """Everything printed in the app window also goes to logs/app_<date>.log (so problems can be checked later)."""
    def __init__(self, *streams): self.streams = streams
    def write(self, s):
        for x in self.streams:
            try: x.write(s); x.flush()
            except Exception: pass
    def flush(self):
        for x in self.streams:
            try: x.flush()
            except Exception: pass


def _log_to_file(config):
    import os, time
    try:
        f = open(os.path.join(config.LOGS, f"app_{time.strftime('%Y-%m-%d')}.log"), "a", encoding="utf-8", buffering=1)
        f.write(f"\n===== started {time.strftime('%H:%M:%S')} =====\n")
        sys.stdout = _Tee(sys.__stdout__, f); sys.stderr = _Tee(sys.__stderr__, f)
    except Exception as ex:
        print(f"(log file not available: {ex})")


_LOCK = None


def _single_instance():
    """Hold a lock for the whole life of the app, taken at the very start (before the Kite login), so a second copy can
    never run - even while the first one is still logging in or loading. Windows: exclusive bind on 127.0.0.1:8764."""
    import socket
    global _LOCK
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        s.bind(("127.0.0.1", 8764)); s.listen(1)
    except OSError:
        s.close(); return False
    _LOCK = s
    return True


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "check"
    if cmd == "check":
        from .check import main as m; m()
    elif cmd == "watch":
        watch()
    elif cmd == "run":
        import socket, webbrowser
        from . import config
        from .auth import get_client
        from .engine import Engine
        from .telegram import Telegram
        config.ensure_folders()
        _log_to_file(config)
        running = not _single_instance()                  # already running? never start a second engine (duplicate alerts / orders)
        if not running:
            with socket.socket() as sk:
                running = sk.connect_ex(("127.0.0.1", 8765)) == 0
        if running and "--check" in sys.argv:
            print("09:10 check: IndexSignals is running. Nothing to do."); return
        if running:
            print("IndexSignals is already running - this second copy will not start (it would send every alert twice).\n"
                  "Opening the running copy's dashboard. You can close this window.")
            webbrowser.open("http://127.0.0.1:8765")
            if "--auto" not in sys.argv:
                import time; time.sleep(8)
            return
        now = config.now_ist()
        if ("--auto" in sys.argv or "--check" in sys.argv) and (now.weekday() >= 5 or now.hour * 60 + now.minute > 15 * 60 + 30):
            print(f"Auto start: market is closed now ({now:%a %d-%b %H:%M}). Nothing to do."); return
        tg = Telegram(outbox=True)
        if "--check" in sys.argv:          # 15-Dec: the 09:10 check found no running app (closed, crashed, or the laptop slept)
            tg.send(f"⚠️ IndexSignals was not running at {now:%H:%M} - starting it now. "
                    "(If today is a market holiday it stops by itself after 09:35.)")
        if not tg.ready:
            print("Telegram is not set up yet - alerts will show only in this window. Run Setup-Telegram.bat to connect it.")
        import threading, webbrowser
        from .dashboard import create_app, serve
        eng = Engine(get_client(), telegram=tg)
        threading.Thread(target=eng.run, daemon=True, name="engine").start()
        print("Dashboard: http://127.0.0.1:8765  (opens in your browser)")
        threading.Timer(4, lambda: webbrowser.open("http://127.0.0.1:8765")).start()
        serve(create_app(eng))
    elif cmd == "kite":
        from . import config
        config.ensure_folders(); config.setup_kite()
    elif cmd == "backup":
        from . import backup
        backup.run(push="--push" in sys.argv)
    elif cmd == "stockhistory":
        from . import config, stockdata
        from .auth import get_client
        config.ensure_folders()
        years = int(sys.argv[2]) if len(sys.argv) > 2 else 5
        stockdata.download(get_client(), years)
    elif cmd == "dashboard":
        import threading, webbrowser
        from . import config
        from .dashboard import create_app, serve
        config.ensure_folders()
        print("Dashboard (view only): http://127.0.0.1:8765")
        threading.Timer(2, lambda: webbrowser.open("http://127.0.0.1:8765")).start()
        serve(create_app(None))
    elif cmd == "telegram":
        from .telegram import setup; setup()
    elif cmd == "dhan":
        from . import dhan
        ok = dhan.main(sys.argv[2:])
        sys.exit(0 if ok else 1)
    elif cmd == "backtest":
        from .backtest_cli import main as m; m(sys.argv[2:])
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
