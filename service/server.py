import hmac
import json
import os
import sys
import time
import traceback
from http.server import BaseHTTPRequestHandler, HTTPServer

import mac
import panel


def make_server(config: dict, state_path: str) -> HTTPServer:
    if not config.get("key"):
        raise ValueError("In der Konfiguration fehlt der Schlüssel (key)")
    key = config["key"].encode("utf-8")
    buttons = config.get("buttons", {})
    modes = {name: mode for name, mode in config["modes"].items() if "quit" in mode or "open" in mode}
    presses = panel.Panel(config, state_path) if buttons else None
    sessions = panel.load_state(state_path, {}) if modes else {}

    def order(name: str, on: bool) -> list:
        if on:
            sessions[name], failed = mac.start_mode(modes[name], sessions.get(name))
        elif name in sessions:
            failed = mac.stop_mode(sessions[name])
            del sessions[name]  # erst danach: bei einem Fehler bleibt die Sitzung für den zweiten Versuch
        else:
            return []
        panel.save_state(state_path, sessions)
        return failed

    class Handler(BaseHTTPRequestHandler):
        timeout = 3  # ohne Threads darf ein stummer Client nicht länger blockieren

        def do_POST(self):
            sent = self.headers.get("X-Panel-Key", "")
            # http.server liest Kopfzeilen als Latin-1; als Bytes vergleicht es auch Umlaute.
            if not hmac.compare_digest(sent.encode("latin-1", "replace"), key):
                return self.reply(401)
            parts = self.path.split("/")
            if len(parts) == 3 and parts[1] == "press" and parts[2] in buttons:
                try:
                    result = presses.press(parts[2])
                except Exception:
                    traceback.print_exc()
                    result = "error"
                return self.reply(200, result)
            if len(parts) == 4 and parts[1] == "mode" and parts[2] in modes and parts[3] in ("on", "off"):
                try:
                    result = json.dumps({"failed": order(parts[2], parts[3] == "on")})
                except Exception:
                    traceback.print_exc()
                    return self.reply(500)
                return self.reply(200, result)
            self.reply(404)

        def reply(self, status: int, text: str = ""):
            print(time.strftime("%d.%m. %H:%M:%S"), self.path, text or status, file=sys.stderr, flush=True)
            body = text.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format, *args):
            pass

    return HTTPServer((config["bind"], config["port"]), Handler)


def main() -> None:
    path = os.path.abspath(sys.argv[1])
    with open(path, encoding="utf-8") as f:
        config = json.load(f)
    make_server(config, os.path.join(os.path.dirname(path), "state.json")).serve_forever()


if __name__ == "__main__":
    main()
