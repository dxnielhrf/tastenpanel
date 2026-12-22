import contextlib
import http.client
import io
import json
import os
import plistlib
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock

SERVICE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "service")
sys.path.insert(0, SERVICE)

import mac
import panel
import server

KEY = "testschluessel"
MINI = {"bind": "127.0.0.1", "port": 0, "key": KEY, "macbook": "127.0.0.1:1",
        "buttons": {"1": "lockin", "2": "calls"},
        "modes": {"lockin": {"focus": True}, "calls": {"focus": True, "remote": True}},
        "focus": {"on": "a", "off": "b", "status": "c", "name": "d"}}
MACBOOK = {"bind": "127.0.0.1", "port": 0, "key": KEY,
           "modes": {"calls": {"quit": ["com.example.a"], "open": ["com.example.b"]}}}
SESSION = {"closed": ["com.example.a"], "opened": ["com.example.b"]}


class ServerTest(unittest.TestCase):
    def setUp(self):
        # Sicherheitsnetz: ein vergessener Mock darf nie echte Programme treffen.
        self.patch(mac.subprocess, "run", side_effect=AssertionError("echter Aufruf"))
        self.press = self.patch(panel.Panel, "press", return_value="on")
        self.start_mode = self.patch(mac, "start_mode", return_value=(SESSION, []))
        self.stop_mode = self.patch(mac, "stop_mode", return_value=[])
        self.log = io.StringIO()
        redirect = contextlib.redirect_stderr(self.log)
        redirect.__enter__()
        self.addCleanup(redirect.__exit__, None, None, None)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.state_path = os.path.join(folder.name, "state.json")

    def patch(self, target, name, **kwargs):
        patcher = mock.patch.object(target, name, **kwargs)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def serve(self, config):
        httpd = server.make_server(config, self.state_path)
        thread = threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.01})
        thread.start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(httpd.shutdown)
        self.port = httpd.server_address[1]

    def post(self, path, key=KEY):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            connection.request("POST", path, headers={} if key is None else {"X-Panel-Key": key})
            response = connection.getresponse()
            return response.status, response.read().decode("utf-8")
        finally:
            connection.close()

    def test_wrong_or_missing_key_is_401(self):
        self.serve(MINI)
        for key in (None, "", "falsch", "schl\xfcssel"):
            for path in ("/press/1", "/"):
                self.assertEqual(self.post(path, key)[0], 401, (key, path))
        self.press.assert_not_called()
        self.assertNotIn(KEY, self.log.getvalue())

    def test_press_returns_result(self):
        self.serve(MINI)
        self.assertEqual(self.post("/press/1"), (200, "on"))
        self.press.assert_called_once_with("1")
        self.assertIn("/press/1 on", self.log.getvalue())
        self.assertNotIn(KEY, self.log.getvalue())

    def test_exception_in_press_answers_error(self):
        self.press.side_effect = KeyError("kaputt")
        self.serve(MINI)
        self.assertEqual(self.post("/press/1"), (200, "error"))
        self.assertIn("Traceback", self.log.getvalue())
        self.assertNotIn(KEY, self.log.getvalue())

    def test_unknown_paths_are_404(self):
        self.serve(MINI)
        for path in ("/press/9", "/press", "/press/1/x", "/mode/calls/on", "/"):
            self.assertEqual(self.post(path)[0], 404, path)
        self.press.assert_not_called()

    def test_unknown_mode_paths_are_404(self):
        self.serve(MACBOOK)
        for path in ("/mode/xyz/on", "/mode/calls/vielleicht", "/mode/calls", "/"):
            self.assertEqual(self.post(path)[0], 404, path)
        self.start_mode.assert_not_called()
        self.stop_mode.assert_not_called()

    def test_macbook_mode_roundtrip(self):
        self.serve(MACBOOK)
        self.assertEqual(self.post("/mode/calls/on"), (200, '{"failed": []}'))
        self.start_mode.assert_called_with(MACBOOK["modes"]["calls"], None)
        with open(self.state_path, encoding="utf-8") as f:
            self.assertEqual(json.load(f), {"calls": SESSION})
        self.post("/mode/calls/on")
        self.start_mode.assert_called_with(MACBOOK["modes"]["calls"], SESSION)
        self.stop_mode.return_value = ["com.example.a"]
        self.assertEqual(self.post("/mode/calls/off"), (200, '{"failed": ["com.example.a"]}'))
        self.assertEqual(self.post("/mode/calls/off"), (200, '{"failed": []}'))
        self.stop_mode.assert_called_once_with(SESSION)

    def test_session_survives_restart(self):
        with open(self.state_path, "w", encoding="utf-8") as f:
            json.dump({"calls": SESSION}, f)
        self.serve(MACBOOK)
        self.post("/mode/calls/off")
        self.stop_mode.assert_called_once_with(SESSION)

    def test_exception_in_mode_is_500_and_keeps_session(self):
        self.serve(MACBOOK)
        self.post("/mode/calls/on")
        self.stop_mode.side_effect = OSError("kaputt")
        self.assertEqual(self.post("/mode/calls/off")[0], 500)
        self.stop_mode.side_effect = None
        self.assertEqual(self.post("/mode/calls/off")[0], 200)
        self.stop_mode.assert_called_with(SESSION)
        self.start_mode.side_effect = OSError("kaputt")
        self.assertEqual(self.post("/mode/calls/on")[0], 500)
        self.assertIn("Traceback", self.log.getvalue())
        self.assertNotIn(KEY, self.log.getvalue())

    def test_press_not_available_on_macbook(self):
        self.serve(MACBOOK)
        self.assertEqual(self.post("/press/1")[0], 404)
        self.press.assert_not_called()

    def test_empty_key_refuses_to_start(self):
        for config in (dict(MINI, key=""), {k: v for k, v in MINI.items() if k != "key"}):
            with self.assertRaises(ValueError):
                server.make_server(config, self.state_path)

    def test_silent_client_does_not_block(self):
        self.serve(MINI)
        silent = socket.create_connection(("127.0.0.1", self.port))
        self.addCleanup(silent.close)
        self.assertEqual(self.post("/press/1"), (200, "on"))

    def test_example_configs_have_no_key(self):
        for name in ("config.mini.example.json", "config.macbook.example.json"):
            with open(os.path.join(SERVICE, name), encoding="utf-8") as f:
                self.assertEqual(json.load(f)["key"], "")


class InstallTest(unittest.TestCase):
    """install.sh mit eigenem HOME und falschem launchctl: nie den echten Dienst anfassen."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = os.path.realpath(folder.name)
        self.home = os.path.join(self.root, "h o&me")
        bin_dir = os.path.join(self.root, "bin")
        self.calls = os.path.join(self.root, "calls")
        os.makedirs(self.home)
        os.makedirs(bin_dir)
        self.fake = os.path.join(bin_dir, "launchctl")
        with open(self.fake, "w") as f:
            f.write('#!/bin/sh\nprintf "[%s]" "$@" >> "$CALLS"; echo >> "$CALLS"\n'
                    '[ "$1" = bootstrap ] || exit 3\n'
                    '[ "$(grep -c "^\\[bootstrap" "$CALLS")" -gt "$FAILS" ] || exit 5\n')
        os.chmod(self.fake, 0o755)
        with open(os.path.join(self.root, "my config.json"), "w") as f:
            f.write("{}")
        self.env = {"HOME": self.home, "PATH": bin_dir + ":/usr/bin:/bin", "CALLS": self.calls, "FAILS": "0"}
        self.assertEqual(shutil.which("launchctl", path=self.env["PATH"]), self.fake)

    def install(self, *args, shell="/bin/bash"):
        return subprocess.run([shell, os.path.join(SERVICE, "install.sh"), *args], cwd=self.root,
                              env=self.env, capture_output=True, text=True, timeout=30)

    def launchctl_calls(self):
        with open(self.calls) as f:
            return f.read().splitlines()

    def test_missing_argument_or_file_fails(self):
        for args in ((), ("fehlt.json",)):
            result = self.install(*args)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("Aufruf", result.stderr)
        self.assertFalse(os.path.exists(self.calls))

    def test_installs_repeatably_in_bash_and_zsh(self):
        plist = os.path.join(self.home, "Library/LaunchAgents/local.tastenpanel.plist")
        for shell in ("/bin/bash", "/bin/zsh"):
            result = self.install("my config.json", shell=shell)
            self.assertEqual(result.returncode, 0, result.stderr)
        with open(plist, "rb") as f:
            job = plistlib.load(f)
        log = os.path.join(self.home, "Library/Logs/tastenpanel.log")
        self.assertEqual(job, {
            "Label": "local.tastenpanel",
            "ProgramArguments": ["/usr/bin/python3",
                                 os.path.join(os.path.realpath(SERVICE), "server.py"),
                                 os.path.join(self.root, "my config.json")],
            "RunAtLoad": True, "KeepAlive": True,
            "StandardOutPath": log, "StandardErrorPath": log})
        uid = os.getuid()
        self.assertEqual(self.launchctl_calls(),
                         ["[bootout][gui/%d/local.tastenpanel]" % uid,
                          "[bootstrap][gui/%d][%s]" % (uid, plist)] * 2)

    def test_bootstrap_is_retried(self):
        self.env["FAILS"] = "2"
        result = self.install("my config.json")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(self.launchctl_calls()), 4)

    def test_bootstrap_gives_up(self):
        self.env["FAILS"] = "99"
        result = self.install("my config.json")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("nicht gestartet", result.stderr)
        self.assertEqual(len(self.launchctl_calls()), 6)


if __name__ == "__main__":
    unittest.main()
