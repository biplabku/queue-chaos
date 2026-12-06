"""Shared helpers for the queue-chaos presets: load the user's code the same way in every subcommand."""
import importlib, os, sys, time


def prepare_path():
    # the user's app usually lives in the directory queue-chaos was started from
    if os.getcwd() not in sys.path:
        sys.path.insert(0, os.getcwd())


def pre_import():
    """Import the modules in QC_PRE_IMPORT (comma separated). `django` also gets django.setup()."""
    for name in filter(None, (m.strip() for m in os.environ.get("QC_PRE_IMPORT", "").split(","))):
        mod = importlib.import_module(name)
        if name == "django":
            mod.setup()


def load_attr(spec, fallbacks=()):
    """Resolve 'module:attr'. Without ':attr' try the fallback names on the module."""
    mod_name, _, attr = spec.partition(":")
    mod = importlib.import_module(mod_name)
    if attr:
        return getattr(mod, attr)
    for name in fallbacks:
        if hasattr(mod, name):
            return getattr(mod, name)
    raise SystemExit(f"{spec}: no attribute given and none of {list(fallbacks)} found in the module")


def emit(kind, job_id):
    wid = os.environ.get("CHAOS_WORKER_ID", "")
    os.write(1, f"{kind} {job_id} {wid} {int(time.time() * 1000)}\n".encode())
