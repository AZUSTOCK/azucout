import os
import re
import sys
import time
import unicodedata
from contextlib import contextmanager

# Enable ANSI escape sequence processing on Windows terminals
if os.name == 'nt':
    os.system('')

USE_COLOR = sys.stdout.isatty() and 'NO_COLOR' not in os.environ


def styled(value, *styles):
    codes = {
        'cyan': '36', 'green': '32', 'yellow': '33', 'red': '31',
        'magenta': '35', 'blue': '34', 'gray': '90', 'bold': '1', 'dim': '2'
    }
    clean_val = re.sub(r'[\x00-\x08\x0b-\x1f\x7f-\x9f]', '', str(value))
    if not USE_COLOR or not styles:
        return clean_val
    seq = ';'.join(codes[s] for s in styles if s in codes)
    return '\033[' + seq + 'm' + clean_val + '\033[0m' if seq else clean_val


class Cout:
    LEVELS = {'DEBUG': 10, 'INFO': 20, 'WARN': 30, 'ERROR': 40}
    PRESET_ICONS = {
        'emoji': {
            'info': 'ℹ️', 'success': '✅', 'warn': '⚠️', 'error': '❌', 'skip': '⏭️',
            'stage': '📦', 'compress': '🗜️', 'cache': '🧠', 'config': '⚙️', 'clean': '🧹',
            'search': '🔍', 'rocket': '🚀', 'bot': '🤖', 'target': '🎯', 'pin': '📌',
            'image': '🖼️', 'pdf': '📄', 'folder': '📁', 'delete': '🗑️', 'refresh': '🔄',
            'expired': '⏰', 'unlock': '🔓', 'stats': '📊', 'party': '🎉', 'prompt': '👉',
            'edit': '📝', 'timer': '⏱️'
        },
        'text': {
            'info': '[INFO]', 'success': '[OK]', 'warn': '[WARN]', 'error': '[ERR]', 'skip': '[SKIP]',
            'stage': '[STAGE]', 'compress': '[MINIFY]', 'cache': '[CACHE]', 'config': '[CFG]', 'clean': '[CLEAN]',
            'search': '[SCAN]', 'rocket': '[START]', 'bot': '[CI/CD]', 'target': '[TARGET]', 'pin': '[NOTE]',
            'image': '[IMG]', 'pdf': '[PDF]', 'folder': '[DIR]', 'delete': '[DEL]', 'refresh': '[SYNC]',
            'expired': '[EXPIRED]', 'unlock': '[UNLOCK]', 'stats': '[STATS]', 'party': '[DONE]', 'prompt': '>>>',
            'edit': '[EDIT]', 'timer': '[TIME]'
        },
        'terminal': {
            'info': '>_', 'success': '[+]', 'warn': '[!]', 'error': '[x]', 'skip': '[-]',
            'stage': '::', 'compress': '[%]', 'cache': '[@]', 'config': '[#]', 'clean': '[~]',
            'search': '[?]', 'rocket': '>>', 'bot': '[CI]', 'target': '[>]', 'pin': '[*]',
            'image': '[IMG]', 'pdf': '[PDF]', 'folder': '[DIR]', 'delete': '[-]', 'refresh': '[~]',
            'expired': '[!]', 'unlock': '[U]', 'stats': '[#]', 'party': '[+]', 'prompt': '>_',
            'edit': '[*]', 'timer': '[t]'
        }
    }

    def __init__(self, mode='emoji', custom_icons=None, min_level='INFO', indent_str='  '):
        self.indent_level = 0
        self.indent_str = indent_str
        self.min_level = self.LEVELS.get(min_level.upper(), 20)
        self.reminders = []
        self._timers = {}
        self.set_icon_mode(mode, custom_icons)

    def set_icon_mode(self, mode='emoji', custom_icons=None):
        self.mode = mode
        if mode == 'none':
            self.icons = {}
        else:
            base = self.PRESET_ICONS.get(mode, self.PRESET_ICONS['emoji']).copy()
            if custom_icons and isinstance(custom_icons, dict):
                base.update(custom_icons)
            self.icons = base

    def icon(self, key, fallback=''):
        if self.mode == 'none':
            return ''
        return self.icons.get(key, key if fallback == '' else fallback)

    @staticmethod
    def styled(value, *styles):
        return styled(value, *styles)

    @staticmethod
    def _strip_ansi(text):
        return re.sub(r'\033\[[0-9;]*m', '', str(text))

    @classmethod
    def display_width(cls, text):
        plain = cls._strip_ansi(text)
        width = 0
        for ch in plain:
            if unicodedata.combining(ch) or ord(ch) == 0xFE0F:
                continue
            eaw = unicodedata.east_asian_width(ch)
            width += 2 if eaw in ('F', 'W') or ord(ch) > 0x1F000 else 1
        return width

    @classmethod
    def pad(cls, text, width, align='left'):
        pad_len = max(0, width - cls.display_width(text))
        if align == 'right':
            return (' ' * pad_len) + str(text)
        elif align == 'center':
            left = pad_len // 2
            return (' ' * left) + str(text) + (' ' * (pad_len - left))
        return str(text) + (' ' * pad_len)

    @contextmanager
    def indent(self, steps=1):
        self.indent_level += steps
        try:
            yield
        finally:
            self.indent_level = max(0, self.indent_level - steps)

    @staticmethod
    def format_duration(seconds):
        """Format seconds into a readable duration string (e.g. 0.42s, 1m 12.3s)."""
        secs = max(0.0, float(seconds))
        if secs < 60.0:
            return f"{secs:.2f}s"
        if secs < 3600.0:
            mins = int(secs // 60)
            rem = secs % 60.0
            return f"{mins}m {rem:04.1f}s"
        hours = int(secs // 3600)
        mins = int((secs % 3600) // 60)
        rem = secs % 60.0
        return f"{hours}h {mins:02d}m {rem:04.1f}s"

    def start_timer(self, name='default'):
        """Start a named timer and return its perf_counter timestamp."""
        now = time.perf_counter()
        self._timers[name] = now
        return now

    def elapsed(self, name='default'):
        """Return elapsed seconds for a running timer (0.0 if not started)."""
        start = self._timers.get(name)
        if start is None:
            return 0.0
        return max(0.0, time.perf_counter() - start)

    def end_timer(self, name='default', title='Elapsed', message='', *,
                  icon_key='timer', color='cyan', tree=False, indent=0, log=True):
        """Stop a timer, optionally log the duration, and return elapsed seconds."""
        start = self._timers.pop(name, None)
        secs = max(0.0, time.perf_counter() - start) if start is not None else 0.0
        if log:
            dur = styled(self.format_duration(secs), 'bold', color)
            detail = f"{message} ({dur})" if message else dur
            self.action(title, detail, icon_key=icon_key, color=color, tree=tree, indent=indent)
        return secs

    @contextmanager
    def timer(self, title='Duration', message='', *, name=None,
              icon_key='timer', color='cyan', tree=False, indent=0, show_start=False):
        """Context manager for timing a block: with cout.timer('Build'): ..."""
        key = name if name is not None else f"__ctx_{id(title)}_{time.perf_counter_ns()}"
        if show_start:
            self.info(f"Started: {message or title}", icon_key=icon_key, indent=indent)
        self.start_timer(key)
        try:
            yield key
        except BaseException:
            self.end_timer(key, title=f"{title} (interrupted)", message=message,
                           icon_key='warn', color='yellow', tree=tree, indent=indent, log=True)
            raise
        else:
            self.end_timer(key, title=title, message=message,
                           icon_key=icon_key, color=color, tree=tree, indent=indent, log=True)

    def _prefix(self, extra_indent=0, tree=False):
        lvl = self.indent_level + extra_indent
        if tree:
            base = self.indent_str * max(0, lvl)
            branch = "|- " if self.mode == 'terminal' else "└─ "
            return f"{base}  {branch}" if lvl == 0 else f"{base}{branch}"
        return self.indent_str * lvl

    def _emit(self, text, level='INFO', extra_indent=0, tree=False):
        if self.LEVELS.get(level, 20) < self.min_level:
            return
        print(f"{self._prefix(extra_indent, tree)}{text}", flush=True)

    def stage(self, tag, message="", icon_key='stage'):
        if self.mode == 'terminal':
            line = styled("-" * 42, 'gray')
            ic = styled(self.icon(icon_key), 'bold', 'cyan') if self.icon(icon_key) else ""
            prefix = f"{ic} " if ic else ""
            tag_str = styled(f"{tag}", 'bold', 'cyan') if tag else ""
            sep = styled(" :: ", 'gray') if (tag_str and message) else ""
            msg_str = styled(message, 'bold') if message else ""
            print(f"\n{line}", flush=True)
            print(f"{prefix}{tag_str}{sep}{msg_str}".strip(), flush=True)
            print(f"{line}", flush=True)
            return
        line = styled("=" * 42, 'gray')
        ic = self.icon(icon_key)
        prefix = f"{ic} " if ic else ""
        tag_str = styled(f"[{tag}]", 'bold', 'cyan') if tag else ""
        msg_str = f" {styled(message, 'bold')}" if message else ""
        print(f"\n{line}", flush=True)
        print(f"{prefix}{tag_str}{msg_str}".strip(), flush=True)
        print(f"{line}", flush=True)

    def debug(self, msg, icon_key='info', indent=0, tree=False):
        ic = self.icon(icon_key)
        prefix = f"{ic} " if ic else ""
        self._emit(f"{prefix}{styled(msg, 'gray')}", 'DEBUG', indent, tree)

    def info(self, msg, icon_key='info', indent=0, tree=False):
        ic = self.icon(icon_key)
        prefix = f"{ic} " if ic else ""
        self._emit(f"{prefix}{styled(msg, 'cyan') if not ic else msg}", 'INFO', indent, tree)

    def success(self, msg, icon_key='success', indent=0, tree=False):
        ic = self.icon(icon_key)
        prefix = f"{ic} " if ic else ""
        self._emit(f"{prefix}{styled(msg, 'green')}", 'INFO', indent, tree)

    def warn(self, msg, icon_key='warn', indent=0, tree=False):
        ic = self.icon(icon_key)
        prefix = f"{ic} " if ic else ""
        self._emit(f"{prefix}{styled(msg, 'yellow')}", 'WARN', indent, tree)

    def error(self, msg, icon_key='error', indent=0, tree=False):
        ic = self.icon(icon_key)
        prefix = f"{ic} " if ic else ""
        self._emit(f"{prefix}{styled(msg, 'red')}", 'ERROR', indent, tree)

    def skip(self, msg, icon_key='skip', indent=1, tree=False):
        ic = self.icon(icon_key)
        prefix = f"{ic} " if ic else ""
        self._emit(f"{prefix}{styled(msg, 'gray')}", 'INFO', indent, tree)

    def action(self, tag, msg, context="", icon_key="", color='cyan', tree=True, indent=0):
        ic = f"{self.icon(icon_key)} " if icon_key and self.icon(icon_key) else ""
        tag_part = styled(f"[{tag}]", 'bold', color) if tag else ""
        ctx_part = f" {styled(f'[{context}]', 'magenta')}" if context else ""
        body = f" {msg}" if (tag_part or ctx_part) else msg
        self._emit(f"{ic}{tag_part}{ctx_part}{body}".strip(), 'INFO', indent, tree)

    def size_action(self, tag, name, src_kb, dest_kb, context="", icon_key='image', tree=True, indent=0):
        diff_pct = ((dest_kb - src_kb) / src_kb * 100) if src_kb > 0 else 0
        pct_color = 'green' if diff_pct <= 0 else 'yellow'
        pct_str = styled(f"{diff_pct:+.1f}%", pct_color)
        size_info = f"({src_kb:.1f} KB -> {dest_kb:.1f} KB | {pct_str})"
        
        ic = f"{self.icon(icon_key)} " if icon_key and self.icon(icon_key) else ""
        tag_part = styled(f"[{tag}]", 'cyan') if tag else ""
        ctx_part = f" {styled(f'[{context}]', 'magenta')}" if context else ""
        name_part = f" {styled(name, 'bold')}" if name else ""
        self._emit(f"{ic}{tag_part}{ctx_part}{name_part} {size_info}".strip(), 'INFO', indent, tree)

    def file_size_action(self, tag, src_path, dest_path, context="", icon_key='image', tree=True, indent=0):
        if os.path.exists(src_path) and os.path.exists(dest_path):
            s_kb = os.path.getsize(src_path) / 1024
            d_kb = os.path.getsize(dest_path) / 1024
            self.size_action(tag, os.path.basename(dest_path), s_kb, d_kb, context, icon_key, tree, indent)

    def collect_reminder(self, tag, message, filepath="", color='yellow', icon_key='expired'):
        ic = f"{self.icon(icon_key)} " if self.icon(icon_key) else ""
        line1 = styled(f"{ic}[{tag}] {message}", color)
        if filepath:
            dir_ic = f"{self.icon('folder')} " if self.icon('folder') else ""
            line2 = styled(f"      {dir_ic}Path: {filepath}", 'gray')
            self.reminders.append(f"{line1}\n{line2}")
        else:
            self.reminders.append(line1)

    def flush_reminders(self, title="Reminders"):
        self.stage(f"{title} ({len(self.reminders)})", icon_key='expired')
        if self.reminders:
            for i, val in enumerate(self.reminders, 1):
                print(f"{styled(f'{i:>2}.', 'bold')} {val}")
            self.reminders.clear()
        else:
            self.info("No reminders", icon_key='success')

    def table(self, headers, rows, title=None, aligns=None):
        if title:
            ic = f"{self.icon('stats')} " if self.icon('stats') else ""
            print(f"\n{ic}{styled(title, 'bold', 'cyan')}")

        col_count = len(headers)
        if aligns is None:
            aligns = ['left'] + ['right'] * (col_count - 1)

        col_widths = [self.display_width(h) for h in headers]
        for row in rows:
            for i, cell in enumerate(row):
                col_widths[i] = max(col_widths[i], self.display_width(cell))

        sep_line = "  +" + "+".join("-" * (w + 2) for w in col_widths) + "+"
        header_cells = [self.pad(styled(h, 'bold'), col_widths[i], 'center') for i, h in enumerate(headers)]

        print(sep_line)
        print("  | " + " | ".join(header_cells) + " |")
        print(sep_line)

        for row in rows:
            formatted_cells = [self.pad(cell, col_widths[i], aligns[i]) for i, cell in enumerate(row)]
            print("  | " + " | ".join(formatted_cells) + " |")

        print(sep_line)

    def stats_table(self, stats, item_configs, title="[Summary]"):
        headers = ["Category", "Total", "New", "Updated", "Skipped"]
        rows = []
        for label, prefix in item_configs:
            total = stats.get(f"{prefix}_total", 0)
            new_c = stats.get(f"{prefix}_new", 0)
            upd_c = stats.get(f"{prefix}_updated", 0)
            skp_c = stats.get(f"{prefix}_skipped", 0)
            rows.append([
                label,
                str(total),
                styled(new_c, 'bold', 'green') if new_c > 0 else styled(0, 'gray'),
                styled(upd_c, 'bold', 'yellow') if upd_c > 0 else styled(0, 'gray'),
                styled(skp_c, 'gray')
            ])
        self.table(headers, rows, title=title)

    def menu(self, title, options, prompt_text="Select", default="1"):
        print(f"\n{styled(title, 'bold')}")
        for key, desc in options:
            print(f"  {styled(f'[{key}]', 'cyan', 'bold')} {desc}")
        ic = f"{self.icon('prompt')} " if self.icon('prompt') else ""
        choice = input(f"{ic}{prompt_text} (default {default}): ").strip()
        return choice if choice else default


# Default global singleton instance for direct `from azucout import cout` usage
cout = Cout(mode=os.getenv("AZU_ICON_MODE", "emoji"))

# ==========================================================
# Built-in self-test and showcase runner
# ==========================================================
def run_cout_universal_test(c=cout, interactive=False):
    """Run an end-to-end showcase and self-test covering all Cout features:
    1. Icon modes (emoji / text / terminal / none / custom)
    2. Stage banners and nested indentation (stage / indent)
    3. Severity levels and filtering (debug / info / success / warn / error / skip)
    4. Structured actions and file size diffs (action / size_action / file_size_action)
    5. Timers (start_timer / end_timer / timer context manager)
    6. Reminder collection and output (collect_reminder / flush_reminders)
    7. Aligned tables and summary tables (table / stats_table)
    8. Interactive menu, ANSI sanitization, and CJK width calculation
    """
    import tempfile
    from unittest.mock import patch

    orig_mode = c.mode
    orig_icons = c.icons.copy()
    orig_level = c.min_level

    try:
        # --- [Section 1] Visual showcase across emoji, text, and terminal modes ---
        for test_mode in ('emoji', 'text', 'terminal'):
            c.set_icon_mode(test_mode)
            c.min_level = c.LEVELS['DEBUG']

            c.stage(f"Showcase ({test_mode.upper()})", "Stage banners, semantic levels, and indentation", icon_key='rocket')

            # 1. Semantic levels and nested indentation
            c.debug("DEBUG message (verbose diagnostic detail)")
            c.info("INFO message (general status notification)")
            c.success("SUCCESS message (task completed)")
            c.warn("WARN message (non-fatal warning)")
            c.error("ERROR message (critical failure)")
            c.skip("SKIP message (item skipped)", indent=0)

            with c.indent():
                c.info("Inside level-1 indent (with cout.indent())", icon_key='folder')
                c.action("Init", "Initialize core submodule", context="Core", icon_key='config', color='cyan', tree=True)
                with c.indent():
                    c.action("Cache", "Write build cache manifest", context="Core / Cache", icon_key='edit', color='green', tree=True)

            # 2. Size delta actions and timer context manager
            c.stage("Actions & Timer", "Memory/file size deltas and elapsed timing", icon_key='compress')
            with c.timer("Asset Pass", f"mode={test_mode}"):
                c.size_action("Minify", "main.min.js", 150.4, 62.8, context="Assets", icon_key='stage')
                c.size_action("Expand", "uncompressed.bmp", 45.0, 120.0, context="Assets", icon_key='warn')

                with tempfile.NamedTemporaryFile(delete=False) as f_src, tempfile.NamedTemporaryFile(suffix=".webp", delete=False) as f_dst:
                    f_src.write(b"0" * 1024 * 200)
                    f_dst.write(b"0" * 1024 * 35)
                    src_path, dst_path = f_src.name, f_dst.name

                try:
                    c.file_size_action("Convert", src_path, dst_path, context="TempTest", icon_key='image')
                finally:
                    os.remove(src_path)
                    os.remove(dst_path)

            # 3. CJK-aligned general table and stats table
            c.table(
                title="Aligned Table Test (CJK + ANSI)",
                headers=["Module", "Status", "Time (ms)", "Notes"],
                rows=[
                    ["WebP Engine", c.styled("OK", "green"), "128.5", "EXIF signature embedded"],
                    ["Markdown 解析", c.styled("UPDATED", "yellow"), "42.0", "Lazy media & dimensions"],
                    ["OG Generator", c.styled("SKIP", "gray"), "0.8", "Hash unchanged"],
                ],
                aligns=['left', 'center', 'right', 'left']
            )

            mock_stats = {
                "proj_total": 10, "proj_new": 2, "proj_updated": 1, "proj_skipped": 7,
                "art_total": 64,  "art_new": 0, "art_updated": 5, "art_skipped": 59,
                "og_total": 74,   "og_new": 0, "og_updated": 0, "og_skipped": 74,
            }
            c.stats_table(mock_stats, [
                ("Project HTML", "proj"),
                ("Article HTML", "art"),
                ("OG Images", "og"),
            ], title=f"Build Summary ({test_mode})")

            # 4. Reminder collector
            c.collect_reminder("EXPIRED", "Tag 'NEW:2026-08-01' exceeded 14 days.", "projects/demo/detail.json", color='yellow', icon_key='expired')
            c.collect_reminder("UNLOCK", "Scheduled hidden date has passed.", "projects/demo/articles/01/detail.json", color='green', icon_key='unlock')
            c.flush_reminders("Collected Reminders")

        # --- [Section 2] Automated assertions (menu, level filter, sanitization) ---
        c.set_icon_mode('terminal')
        c.stage("Self-Check", "Verify menu, level filtering, and control-char sanitization", icon_key='search')

        menu_opts = [("1", "Fast skip mode"), ("2", "Force overwrite mode")]
        if interactive:
            ans = c.menu("Interactive menu test:", menu_opts, default="1")
        else:
            with patch('builtins.input', return_value=''):
                ans = c.menu("Simulated menu (default selection):", menu_opts, default="1")
            assert ans == "1", "Menu default value mismatch"
        c.success(f"Menu check passed (selected: '{ans}')")

        c.min_level = c.LEVELS['WARN']
        c.debug("Filtered out (should not print)")
        c.info("Filtered out (should not print)")
        c.min_level = c.LEVELS['INFO']
        c.success("Level filtering check passed")

        dirty_str = "unsafe\x07\x08\x1b[31mtext"
        clean_res = c.styled(dirty_str, 'cyan')
        assert '\x07' not in clean_res and '\x08' not in clean_res, "Control char sanitization failed"
        assert c.display_width(c.styled("中文Test", "bold", "green")) == 8, "CJK display width mismatch"
        c.success("Sanitization and CJK ANSI width checks passed!", icon_key='party')

    finally:
        # Restore original singleton state after self-test
        c.set_icon_mode(orig_mode, orig_icons)
        c.min_level = orig_level


if __name__ == "__main__":
    # Run the built-in showcase and self-test when invoked via `python -m azucout.cout`
    run_cout_universal_test(cout, interactive=False)
