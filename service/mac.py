import os
import subprocess
import tempfile
from typing import List, Optional, Tuple


class FocusError(RuntimeError):
    pass


def is_running(bundle_id: str) -> bool:
    try:
        result = subprocess.run(["osascript", "-e", 'application id "%s" is running' % bundle_id],
                                capture_output=True, timeout=2)
    except subprocess.TimeoutExpired:
        return False
    return result.returncode == 0 and result.stdout.strip() == b"true"


def quit_app(bundle_id: str) -> bool:
    try:
        result = subprocess.run(["osascript", "-e", 'tell application id "%s" to quit' % bundle_id],
                                capture_output=True, timeout=2)
    except subprocess.TimeoutExpired:
        return True  # Speichern-Dialog offen: nicht darauf warten
    return result.returncode == 0


def open_app(bundle_id: str) -> bool:
    return subprocess.run(["open", "-g", "-b", bundle_id], capture_output=True).returncode == 0


def start_mode(mode: dict, session: Optional[dict]) -> Tuple[dict, List[str]]:
    closed = list(session["closed"]) if session else []
    opened = list(session["opened"]) if session else []
    failed = []
    for wanted_running, key, action, done in ((True, "quit", quit_app, closed),
                                              (False, "open", open_app, opened)):
        for app in mode.get(key, []):
            if is_running(app) != wanted_running:
                continue
            if not action(app):
                failed.append(app)
            elif app not in done:
                done.append(app)
    return {"closed": closed, "opened": opened}, failed


def stop_mode(session: dict) -> List[str]:
    failed = [app for app in session["closed"] if not open_app(app)]
    return failed + [app for app in session["opened"] if not quit_app(app)]


def _shortcut(*args: str) -> None:
    try:
        result = subprocess.run(["shortcuts", "run", *args], capture_output=True, timeout=5)
    except subprocess.TimeoutExpired:
        raise FocusError("Kurzbefehl %s: Zeitüberschreitung" % args[0])
    if result.returncode != 0:
        raise FocusError("Kurzbefehl %s: %s" % (args[0], result.stderr.decode("utf-8", "replace").strip()))


def set_focus(cfg: dict, on: bool) -> None:
    _shortcut(cfg["on"] if on else cfg["off"])


def focus_is_on(cfg: dict) -> bool:
    with tempfile.TemporaryDirectory() as folder:
        path = os.path.join(folder, "focus.txt")
        # public.utf8-plain-text schreibt bei aktivem Fokus keine Datei, der Fokus gälte dann immer als aus.
        _shortcut(cfg["status"], "--output-path", path, "--output-type", "public.plain-text")
        # Ohne aktiven Fokus schreibt der Kurzbefehl keine oder eine leere Datei.
        if not os.path.exists(path):
            return False
        with open(path, encoding="utf-8") as f:
            return f.read().strip() == cfg["name"]
