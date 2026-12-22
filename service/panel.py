import http.client
import json
import os
import sys
from typing import List

import mac


def load_state(path: str, default: dict) -> dict:
    try:
        with open(path, encoding="utf-8") as f:
            state = json.load(f)
    except (OSError, ValueError):
        return default
    return state if isinstance(state, dict) else default


def save_state(path: str, state: dict) -> None:
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(state, f)
    os.replace(path + ".tmp", path)


def send(config: dict, mode: str, on: bool) -> List[str]:
    connection = http.client.HTTPConnection(config["macbook"], timeout=2)
    try:
        connection.connect()
        connection.sock.settimeout(12)  # Programme beenden dauert länger als der Verbindungsaufbau
        connection.request("POST", "/mode/%s/%s" % (mode, "on" if on else "off"),
                           headers={"X-Panel-Key": config["key"]})
        response = connection.getresponse()
        if response.status != 200:
            raise OSError("MacBook antwortet mit %d" % response.status)
        failed = json.loads(response.read())["failed"]
        if not isinstance(failed, list):
            raise ValueError("failed ist keine Liste")
        return failed
    except (http.client.HTTPException, ValueError, KeyError, TypeError) as error:
        raise OSError("unlesbare Antwort vom MacBook: %r" % error) from error
    finally:
        connection.close()


class Panel:
    def __init__(self, config: dict, state_path: str):
        self.config = config
        self.state_path = state_path
        saved = load_state(state_path, {})
        self.state = {key: [name for name in saved.get(key, []) if name in config["modes"]]
                      for key in ("active", "pending")}

    def press(self, button: str) -> str:
        mode = self.config["buttons"][button]
        try:
            return self._press(mode)
        finally:
            save_state(self.state_path, self.state)

    def _press(self, mode: str) -> str:
        modes = self.config["modes"]
        active, pending = self.state["active"], self.state["pending"]
        remote = modes[mode].get("remote")
        try:
            if not mac.focus_is_on(self.config["focus"]):
                active[:] = [name for name in active if modes[name].get("remote")]
        except mac.FocusError as error:
            print(error, file=sys.stderr, flush=True)

        if mode in pending:
            try:
                failed = send(self.config, mode, False)
            except OSError as error:
                print(error, file=sys.stderr, flush=True)
                return "error"
            pending.remove(mode)
            return "error" if failed else "off"

        if mode not in active:
            failed = []
            if remote:
                try:
                    failed = send(self.config, mode, True)
                except OSError as error:
                    print(error, file=sys.stderr, flush=True)
                    return "error"
            active.append(mode)
            if modes[mode].get("focus") and not self._set_focus(True):
                return "error"
            return "error" if failed else "on"

        others_need_focus = any(modes[name].get("focus") for name in active if name != mode)
        released = not modes[mode].get("focus") or others_need_focus or self._set_focus(False)
        delivered, failed = True, []
        if remote:
            try:
                failed = send(self.config, mode, False)
            except OSError as error:
                print(error, file=sys.stderr, flush=True)
                delivered = False
        if released:
            active.remove(mode)
            if not delivered:
                pending.append(mode)
        return "off" if released and delivered and not failed else "error"

    def _set_focus(self, on: bool) -> bool:
        try:
            mac.set_focus(self.config["focus"], on)
        except mac.FocusError as error:
            print(error, file=sys.stderr, flush=True)
            return False
        return True
