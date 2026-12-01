"""Unit tests for azucout."""
import io
import re
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from azucout import Cout, cout, styled, __version__  # noqa: E402

ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")


def strip_ansi(text: str) -> str:
    return ANSI_RE.sub("", text)


class AzucoutTests(unittest.TestCase):
    def test_exports_and_version(self):
        self.assertEqual(__version__, "0.0.1")
        self.assertIsInstance(cout, Cout)

    def test_terminal_mode_output_and_tree(self):
        c = Cout(mode="terminal")
        buf = io.StringIO()
        with redirect_stdout(buf):
            c.stage("DEPLOY", "Preparing release")
            c.info("Checking config")
            c.success("Done")
            c.warn("Watch out")
            c.error("Failed")
            c.skip("Skipped", indent=0)
            with c.indent():
                c.action("STEP", "Writing file", icon_key="edit", tree=True)
        out = strip_ansi(buf.getvalue())
        self.assertIn("------------------------------------------", out)
        self.assertIn(":: DEPLOY :: Preparing release", out)
        self.assertIn(">_ Checking config", out)
        self.assertIn("[+] Done", out)
        self.assertIn("[!] Watch out", out)
        self.assertIn("[x] Failed", out)
        self.assertIn("[-] Skipped", out)
        self.assertIn("|- [*] [STEP] Writing file", out)

    def test_timer_api_and_context_manager(self):
        self.assertEqual(Cout.format_duration(0.42), "0.42s")
        self.assertEqual(Cout.format_duration(72.3), "1m 12.3s")
        self.assertEqual(Cout.format_duration(3665.5), "1h 01m 05.5s")

        c = Cout(mode="terminal")
        c.start_timer("t1")
        self.assertGreaterEqual(c.elapsed("t1"), 0.0)
        secs = c.end_timer("t1", log=False)
        self.assertGreaterEqual(secs, 0.0)
        self.assertEqual(c.elapsed("t1"), 0.0)

        buf = io.StringIO()
        with redirect_stdout(buf):
            with c.timer("Build", "Full site bundle"):
                pass
        self.assertIn("[t] [Build] Full site bundle", strip_ansi(buf.getvalue()))

    def test_cjk_display_width_and_control_char_sanitization(self):
        self.assertEqual(Cout.display_width(styled("中文Test", "bold", "green")), 8)
        cleaned = styled("abc\x07\x08def", "cyan")
        self.assertNotIn("\x07", cleaned)
        self.assertNotIn("\x08", cleaned)

    def test_reminders_and_table(self):
        c = Cout(mode="terminal")
        c.collect_reminder("EXPIRED", "Tag has expired", filepath="demo/detail.json")
        buf = io.StringIO()
        with redirect_stdout(buf):
            c.flush_reminders("Reminders")
            c.table(["Name", "Value"], [["Sample", "42"]], title="Summary")
        out = strip_ansi(buf.getvalue())
        self.assertIn("Reminders (1)", out)
        self.assertIn("demo/detail.json", out)
        self.assertIn("Summary", out)

    def test_logs_version_sync_and_manifest_excludes_logs(self):
        from scripts.sync_version import find_latest_log_version, sync_init_version
        latest, _ = find_latest_log_version(ROOT / "logs")
        self.assertEqual(latest, __version__)
        ver, changed = sync_init_version(ROOT, check=True)
        self.assertEqual(ver, __version__)
        self.assertFalse(changed)
        manifest = (ROOT / "MANIFEST.in").read_text(encoding="utf-8")
        self.assertIn("prune logs", manifest)


if __name__ == "__main__":
    unittest.main()
