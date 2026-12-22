import os
import subprocess
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "service"))

import mac

CALLS = {"quit": ["outlook", "slack", "whatsapp"], "open": ["teams"]}
FOCUS = {"on": "An", "off": "Aus", "status": "Status", "name": "Lock-in"}
TIMEOUT = subprocess.TimeoutExpired("cmd", 2)


def done(returncode=0, stdout=b""):
    return subprocess.CompletedProcess([], returncode, stdout=stdout, stderr=b"")


class Base(unittest.TestCase):
    def setUp(self):
        # Sicherheitsnetz: ein vergessener Mock darf nie echte Programme treffen.
        self.run_mock = self.patch(mac.subprocess, "run", side_effect=AssertionError("echter Aufruf"))

    def patch(self, target, name, **kwargs):
        patcher = mock.patch.object(target, name, **kwargs)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def answer(self, result):
        self.run_mock.side_effect = None
        self.run_mock.return_value = result


class ModeTest(Base):
    def setUp(self):
        super().setUp()
        self.running, self.failing, self.quit, self.opened = set(), set(), [], []
        self.patch(mac, "is_running", new=lambda app: app in self.running)
        self.patch(mac, "quit_app", new=lambda app: self.record(self.quit, app))
        self.patch(mac, "open_app", new=lambda app: self.record(self.opened, app))

    def record(self, log, app):
        log.append(app)
        return app not in self.failing

    def test_start_closes_only_running_apps(self):
        self.running = {"outlook", "slack"}
        session, failed = mac.start_mode(CALLS, None)
        self.assertEqual(session, {"closed": ["outlook", "slack"], "opened": ["teams"]})
        self.assertEqual(failed, [])
        self.assertEqual(self.quit, ["outlook", "slack"])

    def test_teams_already_open_is_not_recorded(self):
        self.running = {"teams"}
        session, _ = mac.start_mode(CALLS, None)
        self.assertEqual(session, {"closed": [], "opened": []})

    def test_second_start_keeps_first_list(self):
        self.running = {"teams"}
        first = {"closed": ["outlook"], "opened": ["teams"]}
        session, _ = mac.start_mode(CALLS, first)
        self.assertEqual(session, first)

    def test_second_start_adds_newly_closed_apps_once(self):
        self.running = {"outlook", "slack", "teams"}
        first = {"closed": ["outlook"], "opened": ["teams"]}
        session, _ = mac.start_mode(CALLS, first)
        self.assertEqual(session, {"closed": ["outlook", "slack"], "opened": ["teams"]})
        self.assertEqual(first, {"closed": ["outlook"], "opened": ["teams"]})

    def test_failed_app_is_reported_and_rest_continues(self):
        self.running = {"outlook", "slack"}
        self.failing = {"outlook"}
        session, failed = mac.start_mode(CALLS, None)
        self.assertEqual(failed, ["outlook"])
        self.assertEqual(session["closed"], ["slack"])

    def test_failed_open_is_reported_and_not_recorded(self):
        self.failing = {"teams"}
        session, failed = mac.start_mode(CALLS, None)
        self.assertEqual(failed, ["teams"])
        self.assertEqual(session["opened"], [])

    def test_missing_keys_mean_empty_lists(self):
        self.assertEqual(mac.start_mode({}, None), ({"closed": [], "opened": []}, []))

    def test_stop_reopens_closed_and_quits_opened(self):
        self.assertEqual(mac.stop_mode({"closed": ["outlook"], "opened": ["teams"]}), [])
        self.assertEqual(self.opened, ["outlook"])
        self.assertEqual(self.quit, ["teams"])

    def test_stop_reports_failures_and_continues(self):
        self.failing = {"outlook", "teams"}
        failed = mac.stop_mode({"closed": ["outlook", "slack"], "opened": ["teams"]})
        self.assertEqual(failed, ["outlook", "teams"])
        self.assertEqual(self.opened, ["outlook", "slack"])


class AppTest(Base):
    def assert_call(self, argv, timeout):
        args, kwargs = self.run_mock.call_args
        self.assertEqual(args[0], argv)
        self.assertEqual(kwargs.get("timeout"), timeout)

    def test_is_running(self):
        self.answer(done(stdout=b"true\n"))
        self.assertTrue(mac.is_running("com.x"))
        self.assert_call(["osascript", "-e", 'application id "com.x" is running'], 2)
        self.answer(done(stdout=b"false\n"))
        self.assertFalse(mac.is_running("com.x"))

    def test_is_running_false_on_error_and_timeout(self):
        self.answer(done(1, b"true\n"))
        self.assertFalse(mac.is_running("com.x"))
        self.run_mock.side_effect = TIMEOUT
        self.assertFalse(mac.is_running("com.x"))

    def test_quit_app(self):
        self.answer(done())
        self.assertTrue(mac.quit_app("com.x"))
        self.assert_call(["osascript", "-e", 'tell application id "com.x" to quit'], 2)

    def test_quit_dialog_does_not_block(self):
        self.run_mock.side_effect = TIMEOUT
        self.assertTrue(mac.quit_app("com.microsoft.Outlook"))

    def test_quit_without_permission_fails(self):
        self.answer(done(1))
        self.assertFalse(mac.quit_app("com.microsoft.Outlook"))

    def test_open_app(self):
        self.answer(done())
        self.assertTrue(mac.open_app("com.x"))
        self.assert_call(["open", "-g", "-b", "com.x"], None)
        self.answer(done(1))
        self.assertFalse(mac.open_app("com.x"))


class FocusTest(Base):
    def shortcut_writes(self, text):
        def run(argv, **kwargs):
            if text is not None:
                with open(argv[argv.index("--output-path") + 1], "w", encoding="utf-8") as f:
                    f.write(text)
            return done()
        self.run_mock.side_effect = run

    def test_set_focus_runs_on_or_off_shortcut(self):
        self.answer(done())
        for on, name in ((True, "An"), (False, "Aus")):
            mac.set_focus(FOCUS, on)
            args, kwargs = self.run_mock.call_args
            self.assertEqual(args[0], ["shortcuts", "run", name])
            self.assertEqual(kwargs["timeout"], 5)

    def test_focus_is_on_compares_name(self):
        self.shortcut_writes("Lock-in\n")
        self.assertTrue(mac.focus_is_on(FOCUS))
        args, kwargs = self.run_mock.call_args
        self.assertEqual(args[0][:4], ["shortcuts", "run", "Status", "--output-path"])
        self.assertEqual(args[0][5:], ["--output-type", "public.plain-text"])
        self.assertEqual(kwargs["timeout"], 5)
        for text in ("", "Schlafen", None):
            self.shortcut_writes(text)
            self.assertFalse(mac.focus_is_on(FOCUS), repr(text))

    def test_set_focus_raises_on_error_and_timeout(self):
        for failure in (done(1), TIMEOUT):
            self.run_mock.side_effect = [failure]
            with self.assertRaises(mac.FocusError):
                mac.set_focus(FOCUS, True)

    def test_focus_is_on_raises_on_error_and_timeout(self):
        for failure in (done(1), TIMEOUT):
            self.run_mock.side_effect = [failure]
            with self.assertRaises(mac.FocusError):
                mac.focus_is_on(FOCUS)


if __name__ == "__main__":
    unittest.main()
