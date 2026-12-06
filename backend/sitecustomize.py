import builtins
import sys as _sys

_orig = builtins.__import__
_seen = set()


def traced(name, *args, **kwargs):
    if name.startswith("data") and name not in _seen:
        _seen.add(name)
        import traceback
        print(f"\n===== FIRST import '{name}' =====")
        traceback.print_stack(limit=6)
        mod = _sys.modules.get("data")
        print("data module:", getattr(mod, "__file__", None), "path:", list(getattr(mod, "__path__", [])))
        print("===============================\n")
    return _orig(name, *args, **kwargs)


builtins.__import__ = traced
