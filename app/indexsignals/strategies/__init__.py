"""Strategy plug-ins: every .py file here (except base) is loaded automatically. See base.py."""
import importlib
import inspect
import pkgutil

from .base import Strategy, Signal  # noqa: F401


def load_all(settings=None):
    """Instantiate every Strategy subclass found in this package, applying settings.json overrides."""
    cfg = (settings or {}).get("strategies", {})
    out = []
    for m in sorted(pkgutil.iter_modules(__path__), key=lambda x: x.name):
        if m.name in ("base",) or m.name.startswith("_"):
            continue
        mod = importlib.import_module(f"{__name__}.{m.name}")
        for _, cls in inspect.getmembers(mod, inspect.isclass):
            if issubclass(cls, Strategy) and cls is not Strategy and cls.__module__ == mod.__name__ and not cls.__dict__.get("abstract", False):
                s = cls()
                c = cfg.get(s.id, {})
                if c.get("enabled", cls.__dict__.get("enabled", True)) is False:     # class default, settings can override
                    continue
                if "tiers" in c: s.tiers = {**s.tiers, **c["tiers"]}
                if "exits" in c: s.exits = {**s.exits, **{k: tuple(v) for k, v in c["exits"].items()}}
                for p in s.params:
                    if p in c: setattr(s, p, c[p])
                out.append(s)
    return out
