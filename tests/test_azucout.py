from __future__ import annotations

import io
import logging
import os
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from azucout import Cout, CoutHandler, ProgressBar, Spinner, cout, prange, styled
from azucout.cout import _default_mode_from_env, _detect_color


class FakeTTY(io.StringIO):
    """In-memory stream that reports isatty() == True."""

    def isatty(self) -> bool:
        return True


class TestColorAndEnv(unittest.TestCase):
    def setUp(self) -> None:
        self._env_backup = {
            k: os.environ.get(k)
            for k in ("AZUCOUT_MODE", "AZU_ICON_MODE", "NO_COLOR", "FORCE_COLOR")
        }

    def tearDown(self) -> None:
        for k, v in self._env_backup.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def test_mode_env_precedence(self) -> None:
        os.environ.pop("AZUCOUT_MODE", None)
        os.environ.pop("AZU_ICON_MODE", None)
        self.assertEqual(_default_mode_from_env(), "emoji")

        os.environ["AZU_ICON_MODE"] = "text"
        self.assertEqual(_default_mode_from_env(), "text")

        os.environ["AZUCOUT_MODE"] = "terminal"
        self.assertEqual(_default_mode_from_env(), "terminal")

    def test_color_detection_precedence(self) -> None:
        os.environ.pop("NO_COLOR", None)
        os.environ.pop("FORCE_COLOR", None)
        self.assertTrue(_detect_color(True))
        self.assertFalse(_detect_color(False))

        os.environ["FORCE_COLOR"] = "1"
        self.assertTrue(_detect_color())
        self.assertEqual(styled("ok", "green"), "\033[32mok\033[0m")

        os.environ["NO_COLOR"] = "1"
        self.assertFalse(_detect_color())
        self.assertEqual(styled("ok", "green"), "ok")
        self.assertTrue(_detect_color(True))

    def test_nested_styled_and_sanitization(self) -> None:
        inner = styled("OK", "green", color=True)
        outer = styled(inner, "bold", color=True)
        self.assertEqual(outer, "\033[1m\033[32mOK\033[0m")
        self.assertEqual(Cout._strip_ansi(outer), "OK")

        mixed = styled(f"{inner} done", "bold", color=True)
        self.assertEqual(mixed, "\033[1m\033[32mOK\033[0m\033[1m done\033[0m")
        self.assertEqual(Cout._strip_ansi(mixed), "OK done")

        dirty = styled("A\x07\x08\x1b[2J\x1b[AB", "cyan", color=True)
        self.assertEqual(Cout._strip_ansi(dirty), "AB")
        self.assertEqual(styled(inner, "bold", color=False), "OK")

    def test_cjk_display_width(self) -> None:
        self.assertEqual(Cout.display_width(styled("中文Test", "bold", "green", color=True)), 8)


class TestStreamsLogAndLevels(unittest.TestCase):
    def test_stream_err_stream_and_log_file(self) -> None:
        out_buf = io.StringIO()
        err_buf = io.StringIO()
        with tempfile.NamedTemporaryFile(delete=False, suffix=".log") as tf:
            log_path = tf.name

        try:
            c = Cout(
                mode="terminal",
                color=True,
                stream=out_buf,
                err_stream=err_buf,
                log_file=log_path,
                log_timestamps=True,
            )
            c.info("stdout msg")
            c.error("stderr msg")
            c.close()

            self.assertIn("stdout msg", out_buf.getvalue())
            self.assertNotIn("stderr msg", out_buf.getvalue())
            self.assertIn("stderr msg", err_buf.getvalue())

            with open(log_path, "r", encoding="utf-8") as fh:
                log_content = fh.read()
            self.assertNotIn("\033[", log_content)
            self.assertIn("stdout msg", log_content)
            self.assertIn("stderr msg", log_content)
        finally:
            if os.path.exists(log_path):
                os.remove(log_path)

    def test_set_level_and_quiet(self) -> None:
        buf = io.StringIO()
        c = Cout(mode="terminal", color=False, stream=buf, quiet=True)
        c.info("hidden info")
        c.warn("hidden warn")
        c.stage("HIDDEN", "banner")
        c.error("shown error")
        self.assertNotIn("hidden", buf.getvalue())
        self.assertIn("shown error", buf.getvalue())

        c.set_quiet(False)
        c.set_level("WARN")
        c.info("filtered info")
        c.warn("shown warn")
        self.assertNotIn("filtered info", buf.getvalue())
        self.assertIn("shown warn", buf.getvalue())

        with self.assertRaises(ValueError):
            c.set_level("INVALID")

    def test_thread_safety(self) -> None:
        buf = io.StringIO()
        c = Cout(mode="terminal", color=False, stream=buf)

        def worker(tid: int) -> None:
            for idx in range(20):
                c.info(f"T{tid}-{idx}")

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(5)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        lines = [ln for ln in buf.getvalue().splitlines() if ln.strip()]
        self.assertEqual(len(lines), 100)


class TestTimersTablesAndReminders(unittest.TestCase):
    def test_timer_summary_and_clear(self) -> None:
        buf = io.StringIO()
        c = Cout(mode="terminal", color=False, stream=buf)
        with c.timer("Build"):
            time.sleep(0.01)
        c.start_timer("pack")
        time.sleep(0.01)
        elapsed = c.end_timer("pack", title="Pack")
        self.assertGreaterEqual(elapsed, 0.0)

        c.timer_summary("Perf Summary", clear=True)
        output = buf.getvalue()
        self.assertIn("Build", output)
        self.assertIn("Pack", output)
        self.assertIn("Total", output)
        self.assertIn("100.0%", output)

        buf2 = io.StringIO()
        c.stream = buf2
        c.timer_summary("Empty Check")
        self.assertIn("No timing records", buf2.getvalue())

    def test_reminders_and_stats_table(self) -> None:
        buf = io.StringIO()
        c = Cout(mode="terminal", color=False, stream=buf)
        c.collect_reminder("EXPIRED", "Tag expired", filepath="a/b.json")
        c.flush_reminders("Maintenance")
        c.stats_table(
            {"js_total": 3, "js_new": 1, "js_updated": 1, "js_skipped": 1},
            [("JS Modules", "js")],
            title="Stats",
        )
        text = buf.getvalue()
        self.assertIn("Maintenance (1)", text)
        self.assertIn("a/b.json", text)
        self.assertIn("JS Modules", text)


class TestSpinnerAndProgressBar(unittest.TestCase):
    def test_spinner_coexistence_tty_and_non_tty(self) -> None:
        tty_buf = FakeTTY()
        c = Cout(mode="terminal", color=True, stream=tty_buf)
        with c.spinner("Syncing", interval=0.02, done_message="Synced") as sp:
            self.assertIsInstance(sp, Spinner)
            time.sleep(0.04)
            sp.update("Almost done")
            c.info("Interleaved log")
            time.sleep(0.04)
        out = tty_buf.getvalue()
        self.assertIn("Interleaved log", out)
        self.assertIn("Synced", out)
        self.assertIsNone(c._active_spinner)

        plain_buf = io.StringIO()
        c2 = Cout(mode="terminal", color=False, stream=plain_buf)
        with c2.spinner("Non-TTY task", done_message="Done"):
            pass
        self.assertIn("Done", plain_buf.getvalue())

    def test_prange_iterable_generator_nested_and_manual(self) -> None:
        tty_buf = FakeTTY()
        c = Cout(mode="terminal", color=False, stream=tty_buf)

        collected = []
        for item in c.prange((i for i in range(4)), title="Gen", total=4):
            collected.append(item)
            if item == 1:
                c.warn("Mid-progress warning")
        self.assertEqual(collected, [0, 1, 2, 3])
        self.assertIn("Mid-progress warning", tty_buf.getvalue())
        self.assertEqual(c._active_bars, [])

        for _ in c.prange(2, title="Outer"):
            for _ in c.prange(2, title="Inner", burn=True):
                pass
        self.assertEqual(c._active_bars, [])

        with c.prange(3, title="Manual") as bar:
            self.assertIsInstance(bar, ProgressBar)
            bar.update(1)
            bar.update(2)
        self.assertEqual(bar.current, 3)
        self.assertEqual(c._active_bars, [])

    def test_top_level_prange_helper(self) -> None:
        orig_stream = cout.stream
        buf = io.StringIO()
        cout.stream = buf
        try:
            vals = list(prange(1, 6, 2, title="Global"))
            self.assertEqual(vals, [1, 3, 5])
        finally:
            cout.stream = orig_stream


class TestInteractivePrompts(unittest.TestCase):
    def test_menu_confirm_and_ask(self) -> None:
        buf = io.StringIO()
        c = Cout(mode="terminal", color=False, stream=buf)

        with patch("builtins.input", return_value="2"):
            self.assertEqual(c.menu("Mode", [("1", "A"), ("2", "B")], default="1"), "2")
        self.assertEqual(c.menu("Mode", [("1", "A")], default="1", interactive=False), "1")

        with patch("builtins.input", side_effect=["invalid", "y"]):
            self.assertTrue(c.confirm("Deploy?", default=False))
        with patch("builtins.input", side_effect=EOFError):
            self.assertFalse(c.confirm("Deploy?", default=False))
        self.assertTrue(c.confirm("Deploy?", default=True, interactive=False))

        with patch("builtins.input", side_effect=["bad", "v1.0.0"]):
            tag = c.ask("Tag", validator=lambda s: s.startswith("v"))
            self.assertEqual(tag, "v1.0.0")
        with patch("builtins.input", side_effect=EOFError):
            self.assertEqual(c.ask("Tag", default="v0.0.1"), "v0.0.1")
        self.assertEqual(c.ask("Tag", default="ci", interactive=False), "ci")




class TestLayoutAndLoggingHelpers(unittest.TestCase):
    def test_rule_panel_kv_and_tree(self) -> None:
        buf = io.StringIO()
        c = Cout(mode="terminal", color=False, stream=buf)

        c.rule("Build Stage", width=30)
        c.panel("第一行\nSecond line", title="摘要")
        c.kv({"版本": "0.0.1", "Mode": "terminal"}, title="Config")
        c.tree({"azucout": {"cout.py": "core", "progress.py": "bars", "tests": ["test_azucout.py"]}}, title="Layout")

        out = buf.getvalue()
        self.assertIn("Build Stage", out)
        self.assertIn("摘要", out)
        self.assertIn("第一行", out)
        self.assertIn("Config", out)
        self.assertIn("版本", out)
        self.assertIn("Layout", out)
        self.assertIn("cout.py: core", out)
        self.assertIn("test_azucout.py", out)

    def test_exception_formatting_and_quiet_visibility(self) -> None:
        err_buf = io.StringIO()
        c = Cout(mode="terminal", color=False, err_stream=err_buf, quiet=True)
        try:
            raise ValueError("invalid config value")
        except ValueError:
            c.exception(title="Load Failed")

        err_out = err_buf.getvalue()
        self.assertIn("Load Failed: ValueError", err_out)
        self.assertIn("invalid config value", err_out)
        self.assertIn("test_exception_formatting_and_quiet_visibility", err_out)

    def test_cout_handler_routing(self) -> None:
        out_buf = io.StringIO()
        err_buf = io.StringIO()
        c = Cout(mode="terminal", color=False, min_level="DEBUG", stream=out_buf, err_stream=err_buf)

        logger = logging.getLogger("azucout.test_handler")
        logger.setLevel(logging.DEBUG)
        logger.propagate = False
        handler = CoutHandler(c, show_logger_name=True)
        logger.handlers = [handler]
        try:
            logger.debug("dbg msg")
            logger.info("inf msg")
            logger.warning("wrn msg")
            logger.error("err msg")
        finally:
            logger.handlers.clear()

        self.assertIn("[azucout.test_handler] dbg msg", out_buf.getvalue())
        self.assertIn("[azucout.test_handler] inf msg", out_buf.getvalue())
        self.assertIn("[azucout.test_handler] wrn msg", out_buf.getvalue())
        self.assertIn("[azucout.test_handler] err msg", err_buf.getvalue())


if __name__ == "__main__":
    unittest.main()
