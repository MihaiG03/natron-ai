"""Natron startup script - loaded by both Natron.exe and NatronRenderer.exe.

Natron sources this from every directory on NATRON_PLUGIN_PATH. It only puts
the natronai package on sys.path; nothing is started here, because in GUI mode
the watcher belongs to the panel (initGui.py) and in headless mode it is
started explicitly by watcher_main.py.

Natron exec()s startup scripts, so __file__ does not exist here - the engine
directory is located from NATRONAI_HOME (set by the launcher) or by looking for
the natronai package on NATRON_PLUGIN_PATH.
"""

import os
import sys


def _natronai_bootstrap():
    candidates = []
    home = os.environ.get("NATRONAI_HOME")
    if home:
        candidates.append(home)
    try:
        candidates.append(os.path.dirname(os.path.abspath(__file__)))
    except NameError:
        pass
    for entry in (os.environ.get("NATRON_PLUGIN_PATH") or "").split(os.pathsep):
        if entry.strip():
            candidates.append(entry.strip())
    candidates.append(os.getcwd())

    for candidate in candidates:
        try:
            if os.path.isdir(os.path.join(candidate, "natronai")):
                root = os.path.abspath(candidate)
                if root not in sys.path:
                    sys.path.insert(0, root)
                return root
        except Exception:
            continue
    return None


_NATRONAI_HOME = _natronai_bootstrap()

if _NATRONAI_HOME:
    try:
        import natronai
        os.environ["NATRONAI_HOME"] = _NATRONAI_HOME
        print("Natron AI V2 engine %s loaded from %s"
              % (natronai.__version__, _NATRONAI_HOME))
    except Exception as _exc:      # never block Natron from starting
        print("Natron AI V2 engine failed to load: %s" % _exc)
else:
    print("Natron AI V2 engine not found (set NATRONAI_HOME to the engine folder)")
