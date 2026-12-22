import contextlib
import http.server
import io
import json
import os
import socket
import sys
import tempfile
import threading
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "service"))

import mac
import panel

CFG = {"buttons": {"1": "lockin", "2": "calls"},
       "modes": {"lockin": {"focus": True}, "calls": {"focus": True, "remote": True}},
       "focus": {"on": "Lock-in an", "off": "Lock-in aus", "status": "Lock-in Status", "name": "Lock-in"}}


class PressTest(unittest.TestCase):
    def setUp(self):
        self.focus, self.focus_broken, self.reachable, self.failed, self.sent = False, False, True, [], []
        # Sicherheitsnetz: ein vergessener Mock darf nie echte Programme treffen.
        self.patch(mac.subprocess, "run", side_effect=AssertionError("echter Aufruf"))
        self.patch(panel.mac, "set_focus", new=self.set_focus)
        self.patch(panel.mac, "focus_is_on", new=lambda cfg: self.focus)
        self.patch(panel, "send", new=self.send)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = os.path.join(folder.name, "state.json")
        self.panel = panel.Panel(CFG, self.path)

    def patch(self, target, name, **kwargs):
        patcher = mock.patch.object(target, name, **kwargs)
        patcher.start()
        self.addCleanup(patcher.stop)

    def set_focus(self, cfg, on):
        if self.focus_broken:
            raise mac.FocusError("kaputt")
        self.focus = on

    def send(self, config, mode, on):
        if not self.reachable:
            raise OSError("schläft")
        self.sent.append((mode, on))
        return self.failed

    def p(self, *buttons):
        return [self.panel.press(button) for button in buttons]

    def test_lockin_toggles(self):
        self.assertEqual(self.p("1"), ["on"])
        self.assertTrue(self.focus)
        self.assertEqual(self.p("1"), ["off"])
        self.assertFalse(self.focus)

    def test_calls_inside_lockin_keeps_focus(self):
        self.assertEqual(self.p("1", "2", "2"), ["on", "on", "off"])
        self.assertTrue(self.focus)
        self.assertEqual(self.sent, [("calls", True), ("calls", False)])

    def test_lockin_ends_during_calls(self):
        self.assertEqual(self.p("1", "2", "1"), ["on", "on", "off"])
        self.assertTrue(self.focus)
        self.assertEqual(self.p("2"), ["off"])
        self.assertFalse(self.focus)

    def test_lockin_started_during_calls_survives(self):
        self.p("2", "1", "2")
        self.assertTrue(self.focus)

    def test_start_with_sleeping_macbook_changes_nothing(self):
        self.reachable = False
        self.assertEqual(self.p("2"), ["error"])
        self.assertFalse(self.focus)
        self.reachable = True
        self.assertEqual(self.p("2"), ["on"])

    def test_end_with_sleeping_macbook_frees_focus_and_retries(self):
        self.p("2")
        self.reachable = False
        self.assertEqual(self.p("2"), ["error"])
        self.assertFalse(self.focus)
        self.reachable = True
        self.assertEqual(self.p("2"), ["off"])
        self.assertEqual(self.sent[-1], ("calls", False))
        self.assertEqual(self.p("2"), ["on"])

    def test_end_with_sleeping_macbook_inside_lockin(self):
        self.p("1", "2")
        self.reachable = False
        self.assertEqual(self.p("2"), ["error"])
        self.assertTrue(self.focus)
        self.reachable = True
        self.assertEqual(self.p("2"), ["off"])
        self.assertTrue(self.focus)
        self.assertEqual(self.sent[-1], ("calls", False))

    def test_stop_with_focus_error_and_sleeping_macbook_retries_both(self):
        self.p("2")
        self.focus_broken, self.reachable = True, False
        self.assertEqual(self.p("2"), ["error"])
        self.focus_broken, self.reachable = False, True
        self.assertEqual(self.p("2"), ["off"])
        self.assertFalse(self.focus)
        self.assertEqual(self.sent[-1], ("calls", False))

    def test_focus_switched_off_on_iphone(self):
        self.p("1")
        self.focus = False
        self.assertEqual(self.p("1"), ["on"])
        self.assertTrue(self.focus)

    def test_focus_switched_off_on_iphone_keeps_calls(self):
        self.p("2")
        self.focus = False
        self.assertEqual(self.p("2"), ["off"])
        self.assertEqual(self.sent[-1], ("calls", False))

    def test_unknown_focus_status_keeps_state(self):
        self.p("1")
        with mock.patch.object(panel.mac, "focus_is_on", side_effect=mac.FocusError("x")):
            self.assertEqual(self.p("1"), ["off"])

    def test_focus_error_on_start_next_press_cleans_up(self):
        self.focus_broken = True
        self.assertEqual(self.p("2"), ["error"])
        self.focus_broken = False
        self.assertEqual(self.p("2"), ["off"])

    def test_focus_error_on_stop_next_press_retries(self):
        self.p("1")
        self.focus_broken = True
        self.assertEqual(self.p("1"), ["error"])
        self.focus_broken = False
        self.assertEqual(self.p("1"), ["off"])
        self.assertFalse(self.focus)

    def test_failed_app_gives_error_tone_but_mode_is_on(self):
        self.failed = ["com.microsoft.Outlook"]
        self.assertEqual(self.p("2"), ["error"])
        self.failed = []
        self.assertEqual(self.p("2"), ["off"])

    def test_failed_app_on_stop_gives_error_tone_but_mode_is_off(self):
        self.p("2")
        self.failed = ["com.microsoft.Outlook"]
        self.assertEqual(self.p("2"), ["error"])
        self.failed = []
        self.assertEqual(self.p("2"), ["on"])

    def test_state_survives_restart(self):
        self.p("2")
        self.panel = panel.Panel(CFG, self.path)
        self.assertEqual(self.p("2"), ["off"])

    def test_crash_while_saving_keeps_old_state(self):
        panel.save_state(self.path, {"alt": 1})
        with mock.patch.object(panel.json, "dump", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                panel.save_state(self.path, {"neu": 2})
        self.assertEqual(panel.load_state(self.path, {}), {"alt": 1})

    def test_broken_state_file_starts_empty(self):
        with open(self.path, "w") as f:
            f.write("{kaputt")
        self.panel = panel.Panel(CFG, self.path)
        self.assertEqual(self.p("1"), ["on"])

    def press_logged(self, button):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            result = self.panel.press(button)
        return result, err.getvalue()

    def test_focus_error_is_logged(self):
        self.focus_broken = True
        result, log = self.press_logged("1")
        self.assertEqual(result, "error")
        self.assertIn("kaputt", log)

    def test_status_error_is_logged(self):
        self.p("1")
        with mock.patch.object(panel.mac, "focus_is_on", side_effect=mac.FocusError("Status kaputt")):
            result, log = self.press_logged("1")
        self.assertEqual(result, "off")
        self.assertIn("Status kaputt", log)

    def test_macbook_error_is_logged(self):
        broken = mock.patch.object(panel, "send", side_effect=OSError("MacBook antwortet mit 401"))
        with broken:
            result, log = self.press_logged("2")
        self.assertEqual((result, log.count("401")), ("error", 1), "an")
        self.p("2")
        with broken:
            result, log = self.press_logged("2")
            self.assertEqual((result, log.count("401")), ("error", 1), "aus")
            result, log = self.press_logged("2")
            self.assertEqual((result, log.count("401")), ("error", 1), "pending")

    def test_removed_mode_in_state_file_is_ignored(self):
        panel.save_state(self.path, {"active": ["weg", "lockin"], "pending": ["weg"]})
        self.panel = panel.Panel(CFG, self.path)
        self.focus = True
        self.assertEqual(self.p("1"), ["off"])
        self.assertEqual(panel.load_state(self.path, {}), {"active": [], "pending": []})

    def test_empty_state_file_starts_empty(self):
        panel.save_state(self.path, {})
        self.panel = panel.Panel(CFG, self.path)
        self.assertEqual(self.p("1"), ["on"])

    def test_unknown_button(self):
        with self.assertRaises(KeyError):
            self.panel.press("9")


class SendTest(unittest.TestCase):
    def serve(self, status, body):
        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                ok = self.path == "/mode/calls/on" and self.headers["X-Panel-Key"] == "k"
                self.send_response(status if ok else 404)
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return {"macbook": "127.0.0.1:%d" % server.server_port, "key": "k"}

    def test_send_returns_failed_list(self):
        config = self.serve(200, json.dumps({"failed": ["x"]}).encode())
        self.assertEqual(panel.send(config, "calls", True), ["x"])

    def test_send_refused_or_wrong_status_is_oserror(self):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        with self.assertRaises(OSError):
            panel.send({"macbook": "127.0.0.1:%d" % port, "key": "k"}, "calls", True)
        with self.assertRaises(OSError):
            panel.send(self.serve(401, b'{"failed": []}'), "calls", True)

    def test_send_malformed_answer_is_oserror(self):
        for body in (b"kaputt", b"{}", b"[]", b'{"failed": "x"}'):
            with self.subTest(body=body), self.assertRaises(OSError):
                panel.send(self.serve(200, body), "calls", True)


if __name__ == "__main__":
    unittest.main()
