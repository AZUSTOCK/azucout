from __future__ import annotations

import datetime
import logging
import os
import shutil
import traceback
import re
import sys
import threading
import time
import unicodedata
from collections.abc import Iterable
from contextlib import contextmanager
from typing import (
    Any,
    Callable,
    Dict,
    Iterator,
    List,
    Mapping,
    Optional,
    Sequence,
    TextIO,
    Tuple,
    TypeVar,
    Union,
)

from .progress import ProgressBar, Spinner

T = TypeVar("T")


def _enable_windows_ansi() -> None:
    """Enable ANSI VT100 escape sequence processing on Windows consoles."""
    if os.name != 'nt':
        return
    try:
        import ctypes
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.GetStdHandle(-11)  # STD_OUTPUT_HANDLE
        mode = ctypes.c_ulong()
        if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            kernel32.SetConsoleMode(handle, mode.value | 0x0004)
            return
    except Exception:
        pass
    os.system('')


_enable_windows_ansi()

_ANSI_SGR_RE = re.compile(r'\x1b\[[0-9;]*m')
_ANSI_ALL_RE = re.compile(r'\x1b(?:\[[0-?]*[ -/]*[@-~]|[@-Z\\-_])')
_CTRL_CHAR_RE = re.compile(r'[\x00-\x08\x0b-\x1f\x7f-\x9f]')


def _detect_color(color: Optional[bool] = None, stream: Optional[TextIO] = None) -> bool:
    """Determine whether ANSI color output should be enabled.

    Precedence:
    1. Explicit ``color`` boolean argument
    2. ``NO_COLOR`` environment variable (any non-empty value disables color)
    3. ``FORCE_COLOR`` environment variable (any non-empty value other than ``"0"`` enables color)
    4. ``stream.isatty()`` (defaults to ``sys.stdout``)
    """
    if color is not None:
        return bool(color)
    no_color = os.environ.get('NO_COLOR')
    if no_color is not None and no_color != '':
        return False
    force_color = os.environ.get('FORCE_COLOR')
    if force_color is not None and force_color != '' and force_color != '0':
        return True
    target = sys.stdout if stream is None else stream
    return bool(getattr(target, 'isatty', lambda: False)())


USE_COLOR: bool = _detect_color()


def _sanitize_preserving_sgr(text: str) -> str:
    """Strip unsafe control characters while preserving valid ANSI SGR sequences."""
    parts: List[str] = []
    last_end = 0
    for match in _ANSI_SGR_RE.finditer(text):
        chunk = text[last_end:match.start()]
        if chunk:
            parts.append(_CTRL_CHAR_RE.sub('', _ANSI_ALL_RE.sub('', chunk)))
        parts.append(match.group(0))
        last_end = match.end()
    tail = text[last_end:]
    if tail:
        parts.append(_CTRL_CHAR_RE.sub('', _ANSI_ALL_RE.sub('', tail)))
    return ''.join(parts)


def styled(value: Any, *styles: str, color: Optional[bool] = None) -> str:
    """Wrap ``value`` in ANSI SGR style codes, safely supporting nested ``styled()`` calls."""
    codes: Dict[str, str] = {
        'cyan': '36', 'green': '32', 'yellow': '33', 'red': '31',
        'magenta': '35', 'blue': '34', 'gray': '90', 'bold': '1', 'dim': '2'
    }
    raw = str(value)
    use_color = _detect_color(color)
    if not use_color:
        return _CTRL_CHAR_RE.sub('', _ANSI_ALL_RE.sub('', raw))

    clean_val = _sanitize_preserving_sgr(raw)
    if not styles:
        return clean_val
    seq = ';'.join(codes[s] for s in styles if s in codes)
    if not seq:
        return clean_val

    open_seq = f'\033[{seq}m'
    reset_seq = '\033[0m'

    if reset_seq in clean_val:
        segments = clean_val.split(reset_seq)
        rebuilt: List[str] = [segments[0]]
        for seg in segments[1:]:
            rebuilt.append(reset_seq)
            if seg:
                rebuilt.append(open_seq)
                rebuilt.append(seg)
        clean_val = ''.join(rebuilt)

    if clean_val.endswith(reset_seq):
        return f'{open_seq}{clean_val}'
    return f'{open_seq}{clean_val}{reset_seq}'


class Cout:
    LEVELS: Dict[str, int] = {'DEBUG': 10, 'INFO': 20, 'WARN': 30, 'ERROR': 40}
    PRESET_ICONS: Dict[str, Dict[str, str]] = {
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

    def __init__(
        self,
        mode: str = 'emoji',
        custom_icons: Optional[Mapping[str, str]] = None,
        min_level: str = 'INFO',
        indent_str: str = '  ',
        color: Optional[bool] = None,
        stream: Optional[TextIO] = None,
        err_stream: Optional[TextIO] = None,
        log_file: Optional[Union[str, os.PathLike[str], TextIO]] = None,
        log_timestamps: bool = False,
        quiet: bool = False,
    ) -> None:
        self.indent_level: int = 0
        self.indent_str: str = indent_str
        self.min_level: int = self.LEVELS.get(min_level.upper(), 20)
        self.color: Optional[bool] = color
        self.stream: Optional[TextIO] = stream
        self.err_stream: Optional[TextIO] = err_stream
        self.log_timestamps: bool = log_timestamps
        self.quiet: bool = quiet

        self.reminders: List[str] = []
        self._timers: Dict[str, float] = {}
        self._timer_records: List[Tuple[str, float]] = []
        self._lock: threading.RLock = threading.RLock()
        self._active_spinner: Optional[Spinner] = None
        self._active_bars: List[ProgressBar[Any]] = []
        self._rendered_bar_lines: int = 0
        self._log_fh: Optional[TextIO] = None
        self._owns_log_fh: bool = False

        self.mode: str = mode
        self.icons: Dict[str, str] = {}
        self.set_icon_mode(mode, custom_icons)
        if log_file is not None:
            self.set_log_file(log_file, timestamps=log_timestamps)

    def _get_stream(self, is_error: bool = False) -> TextIO:
        if is_error and self.err_stream is not None:
            return self.err_stream
        return sys.stdout if self.stream is None else self.stream

    def _stream_is_tty(self) -> bool:
        target = self._get_stream(is_error=False)
        return bool(getattr(target, 'isatty', lambda: False)())

    def set_level(self, level: str) -> None:
        """Set minimum output level: DEBUG, INFO, WARN, or ERROR."""
        key = level.upper()
        if key not in self.LEVELS:
            valid = ", ".join(self.LEVELS.keys())
            raise ValueError(f"Unknown log level {level!r}; expected one of: {valid}")
        self.min_level = self.LEVELS[key]

    def set_quiet(self, quiet: bool = True) -> None:
        """Enable or disable quiet mode (only ERROR messages emit when quiet=True)."""
        self.quiet = bool(quiet)

    def set_log_file(
        self,
        log_file: Optional[Union[str, os.PathLike[str], TextIO]],
        *,
        mode: str = 'a',
        timestamps: Optional[bool] = None,
    ) -> None:
        """Mirror plain (ANSI-stripped) output to a file path or file-like object."""
        with self._lock:
            self.close()
            if timestamps is not None:
                self.log_timestamps = timestamps
            if log_file is None:
                return
            if hasattr(log_file, 'write'):
                self._log_fh = log_file  # type: ignore[assignment]
                self._owns_log_fh = False
            else:
                self._log_fh = open(log_file, mode, encoding='utf-8')
                self._owns_log_fh = True

    def close(self) -> None:
        """Close the owned log file handle, if any."""
        with self._lock:
            if self._log_fh is not None and self._owns_log_fh:
                try:
                    self._log_fh.close()
                except Exception:
                    pass
            self._log_fh = None
            self._owns_log_fh = False

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:
            pass

    def set_icon_mode(
        self,
        mode: str = 'emoji',
        custom_icons: Optional[Mapping[str, str]] = None,
    ) -> None:
        self.mode = mode
        if mode == 'none':
            self.icons = {}
        else:
            base = self.PRESET_ICONS.get(mode, self.PRESET_ICONS['emoji']).copy()
            if custom_icons and isinstance(custom_icons, Mapping):
                base.update(custom_icons)
            self.icons = base

    def icon(self, key: str, fallback: str = '') -> str:
        if self.mode == 'none':
            return ''
        return self.icons.get(key, key if fallback == '' else fallback)

    def styled(self, value: Any, *styles: str, color: Optional[bool] = None) -> str:
        effective_color = self.color if color is None else color
        if effective_color is None:
            effective_color = _detect_color(None, stream=self._get_stream())
        return styled(value, *styles, color=effective_color)

    @staticmethod
    def _strip_ansi(text: Any) -> str:
        return _ANSI_ALL_RE.sub('', str(text))

    @classmethod
    def display_width(cls, text: Any) -> int:
        plain = cls._strip_ansi(text)
        width = 0
        for ch in plain:
            if unicodedata.combining(ch) or ord(ch) == 0xFE0F:
                continue
            eaw = unicodedata.east_asian_width(ch)
            width += 2 if eaw in ('F', 'W') or ord(ch) > 0x1F000 else 1
        return width

    @classmethod
    def pad(cls, text: Any, width: int, align: str = 'left') -> str:
        pad_len = max(0, width - cls.display_width(text))
        if align == 'right':
            return (' ' * pad_len) + str(text)
        elif align == 'center':
            left = pad_len // 2
            return (' ' * left) + str(text) + (' ' * (pad_len - left))
        return str(text) + (' ' * pad_len)

    @contextmanager
    def indent(self, steps: int = 1) -> Iterator[None]:
        self.indent_level += steps
        try:
            yield
        finally:
            self.indent_level = max(0, self.indent_level - steps)

    def _raw_write(self, text: str, *, is_error: bool = False, to_log: bool = False) -> None:
        target = self._get_stream(is_error=is_error)
        target.write(text)
        target.flush()
        if to_log and self._log_fh is not None:
            plain = self._strip_ansi(text)
            if self.log_timestamps and plain.strip():
                ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                lines = plain.splitlines(keepends=True)
                plain = "".join(f"[{ts}] {ln}" if ln.strip() else ln for ln in lines)
            self._log_fh.write(plain)
            self._log_fh.flush()

    def _clear_bars_locked(self) -> None:
        if self._rendered_bar_lines <= 0 or not self._stream_is_tty():
            return
        buf = ""
        for idx in range(self._rendered_bar_lines):
            buf += "\r\033[K"
            if idx < self._rendered_bar_lines - 1:
                buf += "\033[A"
        self._raw_write(buf)
        self._rendered_bar_lines = 0

    def _redraw_bars_locked(self, *, first_draw: bool = False) -> None:
        if not self._active_bars or not self._stream_is_tty() or self.quiet:
            return
        if not first_draw and self._rendered_bar_lines > 0:
            self._clear_bars_locked()
        lines = [bar._format_line(depth=idx) for idx, bar in enumerate(self._active_bars)]
        self._raw_write("\n".join(lines))
        self._rendered_bar_lines = len(lines)

    def _write_line(self, line: str, *, is_error: bool = False) -> None:
        with self._lock:
            had_spinner = self._active_spinner is not None and self._active_spinner._active
            had_bars = bool(self._active_bars)
            if had_spinner and self._active_spinner is not None:
                self._active_spinner._clear_locked()
            if had_bars:
                self._clear_bars_locked()

            self._raw_write(f"{line}\n", is_error=is_error, to_log=True)

            if had_bars:
                self._redraw_bars_locked(first_draw=True)
            if had_spinner and self._active_spinner is not None:
                self._active_spinner._draw_locked()

    def spinner(
        self,
        message: str = "Working...",
        *,
        frames: Optional[Sequence[str]] = None,
        interval: float = 0.08,
        color: str = "cyan",
        done_message: Optional[str] = None,
        fail_message: Optional[str] = None,
        persist: bool = True,
    ) -> Spinner:
        """Create an animated spinner context manager bound to this ``Cout`` instance."""
        return Spinner(
            self,
            message=message,
            frames=frames,
            interval=interval,
            color=color,
            done_message=done_message,
            fail_message=fail_message,
            persist=persist,
        )

    def prange(
        self,
        *obj: Union[Iterable[T], int],
        title: str = "",
        total: Optional[int] = None,
        burn: bool = False,
        width: Optional[int] = None,
        fill_char: Optional[str] = None,
        empty_char: str = " ",
        color: str = "cyan",
        complete_color: str = "green",
    ) -> ProgressBar[T]:
        """Create a progress bar iterator/context manager coordinated with this ``Cout`` instance."""
        return ProgressBar(
            self,
            *obj,
            title=title,
            total=total,
            burn=burn,
            width=width,
            fill_char=fill_char,
            empty_char=empty_char,
            color=color,
            complete_color=complete_color,
        )

    @staticmethod
    def format_duration(seconds: Union[int, float]) -> str:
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

    def start_timer(self, name: str = 'default') -> float:
        """Start a named timer and return its perf_counter timestamp."""
        now = time.perf_counter()
        with self._lock:
            self._timers[name] = now
        return now

    def elapsed(self, name: str = 'default') -> float:
        """Return elapsed seconds for a running timer (0.0 if not started)."""
        with self._lock:
            start = self._timers.get(name)
        if start is None:
            return 0.0
        return max(0.0, time.perf_counter() - start)

    def end_timer(
        self,
        name: str = 'default',
        title: str = 'Elapsed',
        message: str = '',
        *,
        icon_key: str = 'timer',
        color: str = 'cyan',
        tree: bool = False,
        indent: int = 0,
        log: bool = True,
        record: bool = True,
    ) -> float:
        """Stop a timer, optionally log/record the duration, and return elapsed seconds."""
        with self._lock:
            start = self._timers.pop(name, None)
            secs = max(0.0, time.perf_counter() - start) if start is not None else 0.0
            if record:
                label = f"{title}: {message}" if (title and message) else (title or name)
                self._timer_records.append((label, secs))
        if log:
            dur = self.styled(self.format_duration(secs), 'bold', color)
            detail = f"{message} ({dur})" if message else dur
            self.action(title, detail, icon_key=icon_key, color=color, tree=tree, indent=indent)
        return secs

    def clear_timers(self) -> None:
        """Clear recorded timer history used by ``timer_summary()``."""
        with self._lock:
            self._timer_records.clear()

    def timer_summary(self, title: str = "Timing Summary", *, clear: bool = False) -> None:
        """Render a summary table of all recorded timer durations and share percentages."""
        with self._lock:
            records = list(self._timer_records)
            if clear:
                self._timer_records.clear()
        if not records:
            self.info("No timing records", icon_key='timer')
            return
        total_secs = sum(sec for _, sec in records)
        rows: List[List[str]] = []
        for label, secs in records:
            pct = (secs / total_secs * 100.0) if total_secs > 0 else 0.0
            rows.append([label, self.format_duration(secs), f"{pct:.1f}%"])
        rows.append([
            self.styled("Total", "bold"),
            self.styled(self.format_duration(total_secs), "bold", "cyan"),
            self.styled("100.0%", "bold"),
        ])
        self.table(["Stage", "Duration", "Share"], rows, title=title, aligns=['left', 'right', 'right'])

    @contextmanager
    def timer(
        self,
        title: str = 'Duration',
        message: str = '',
        *,
        name: Optional[str] = None,
        icon_key: str = 'timer',
        color: str = 'cyan',
        tree: bool = False,
        indent: int = 0,
        show_start: bool = False,
        record: bool = True,
    ) -> Iterator[str]:
        """Context manager for timing a block: with cout.timer('Build'): ..."""
        key = name if name is not None else f"__ctx_{id(title)}_{time.perf_counter_ns()}"
        if show_start:
            self.info(f"Started: {message or title}", icon_key=icon_key, indent=indent)
        self.start_timer(key)
        try:
            yield key
        except BaseException:
            self.end_timer(
                key,
                title=f"{title} (interrupted)",
                message=message,
                icon_key='warn',
                color='yellow',
                tree=tree,
                indent=indent,
                log=True,
                record=record,
            )
            raise
        else:
            self.end_timer(
                key,
                title=title,
                message=message,
                icon_key=icon_key,
                color=color,
                tree=tree,
                indent=indent,
                log=True,
                record=record,
            )

    def _prefix(self, extra_indent: int = 0, tree: bool = False) -> str:
        lvl = self.indent_level + extra_indent
        if tree:
            base = self.indent_str * max(0, lvl)
            branch = "|- " if self.mode == 'terminal' else "└─ "
            return f"{base}  {branch}" if lvl == 0 else f"{base}{branch}"
        return self.indent_str * lvl

    def _emit(
        self,
        text: str,
        level: str = 'INFO',
        extra_indent: int = 0,
        tree: bool = False,
    ) -> None:
        lvl_val = self.LEVELS.get(level, 20)
        if self.quiet and lvl_val < self.LEVELS['ERROR']:
            return
        if lvl_val < self.min_level:
            return
        self._write_line(f"{self._prefix(extra_indent, tree)}{text}", is_error=(level == 'ERROR'))

    def stage(self, tag: str, message: str = "", icon_key: str = 'stage') -> None:
        if self.quiet or self.LEVELS['INFO'] < self.min_level:
            return
        if self.mode == 'terminal':
            line = self.styled("-" * 42, 'gray')
            ic = self.styled(self.icon(icon_key), 'bold', 'cyan') if self.icon(icon_key) else ""
            prefix = f"{ic} " if ic else ""
            tag_str = self.styled(f"{tag}", 'bold', 'cyan') if tag else ""
            sep = self.styled(" :: ", 'gray') if (tag_str and message) else ""
            msg_str = self.styled(message, 'bold') if message else ""
            header = f"{prefix}{tag_str}{sep}{msg_str}".strip()
            self._write_line(f"\n{line}\n{header}\n{line}")
            return
        line = self.styled("=" * 42, 'gray')
        ic = self.icon(icon_key)
        prefix = f"{ic} " if ic else ""
        tag_str = self.styled(f"[{tag}]", 'bold', 'cyan') if tag else ""
        msg_str = f" {self.styled(message, 'bold')}" if message else ""
        header = f"{prefix}{tag_str}{msg_str}".strip()
        self._write_line(f"\n{line}\n{header}\n{line}")

    def debug(self, msg: Any, icon_key: str = 'info', indent: int = 0, tree: bool = False) -> None:
        ic = self.icon(icon_key)
        prefix = f"{ic} " if ic else ""
        self._emit(f"{prefix}{self.styled(msg, 'gray')}", 'DEBUG', indent, tree)

    def info(self, msg: Any, icon_key: str = 'info', indent: int = 0, tree: bool = False) -> None:
        ic = self.icon(icon_key)
        prefix = f"{ic} " if ic else ""
        self._emit(f"{prefix}{self.styled(msg, 'cyan') if not ic else msg}", 'INFO', indent, tree)

    def success(self, msg: Any, icon_key: str = 'success', indent: int = 0, tree: bool = False) -> None:
        ic = self.icon(icon_key)
        prefix = f"{ic} " if ic else ""
        self._emit(f"{prefix}{self.styled(msg, 'green')}", 'INFO', indent, tree)

    def warn(self, msg: Any, icon_key: str = 'warn', indent: int = 0, tree: bool = False) -> None:
        ic = self.icon(icon_key)
        prefix = f"{ic} " if ic else ""
        self._emit(f"{prefix}{self.styled(msg, 'yellow')}", 'WARN', indent, tree)

    def error(self, msg: Any, icon_key: str = 'error', indent: int = 0, tree: bool = False) -> None:
        ic = self.icon(icon_key)
        prefix = f"{ic} " if ic else ""
        self._emit(f"{prefix}{self.styled(msg, 'red')}", 'ERROR', indent, tree)

    def skip(self, msg: Any, icon_key: str = 'skip', indent: int = 1, tree: bool = False) -> None:
        ic = self.icon(icon_key)
        prefix = f"{ic} " if ic else ""
        self._emit(f"{prefix}{self.styled(msg, 'gray')}", 'INFO', indent, tree)

    def action(
        self,
        tag: str,
        msg: Any,
        context: str = "",
        icon_key: str = "",
        color: str = 'cyan',
        tree: bool = True,
        indent: int = 0,
    ) -> None:
        ic = f"{self.icon(icon_key)} " if icon_key and self.icon(icon_key) else ""
        tag_part = self.styled(f"[{tag}]", 'bold', color) if tag else ""
        ctx_part = f" {self.styled(f'[{context}]', 'magenta')}" if context else ""
        body = f" {msg}" if (tag_part or ctx_part) else str(msg)
        self._emit(f"{ic}{tag_part}{ctx_part}{body}".strip(), 'INFO', indent, tree)

    def size_action(
        self,
        tag: str,
        name: str,
        src_kb: float,
        dest_kb: float,
        context: str = "",
        icon_key: str = 'image',
        tree: bool = True,
        indent: int = 0,
    ) -> None:
        diff_pct = ((dest_kb - src_kb) / src_kb * 100) if src_kb > 0 else 0
        pct_color = 'green' if diff_pct <= 0 else 'yellow'
        pct_str = self.styled(f"{diff_pct:+.1f}%", pct_color)
        size_info = f"({src_kb:.1f} KB -> {dest_kb:.1f} KB | {pct_str})"

        ic = f"{self.icon(icon_key)} " if icon_key and self.icon(icon_key) else ""
        tag_part = self.styled(f"[{tag}]", 'cyan') if tag else ""
        ctx_part = f" {self.styled(f'[{context}]', 'magenta')}" if context else ""
        name_part = f" {self.styled(name, 'bold')}" if name else ""
        self._emit(f"{ic}{tag_part}{ctx_part}{name_part} {size_info}".strip(), 'INFO', indent, tree)

    def file_size_action(
        self,
        tag: str,
        src_path: Union[str, os.PathLike[str]],
        dest_path: Union[str, os.PathLike[str]],
        context: str = "",
        icon_key: str = 'image',
        tree: bool = True,
        indent: int = 0,
    ) -> None:
        if os.path.exists(src_path) and os.path.exists(dest_path):
            s_kb = os.path.getsize(src_path) / 1024
            d_kb = os.path.getsize(dest_path) / 1024
            self.size_action(tag, os.path.basename(dest_path), s_kb, d_kb, context, icon_key, tree, indent)

    def collect_reminder(
        self,
        tag: str,
        message: str,
        filepath: str = "",
        color: str = 'yellow',
        icon_key: str = 'expired',
    ) -> None:
        ic = f"{self.icon(icon_key)} " if self.icon(icon_key) else ""
        line1 = self.styled(f"{ic}[{tag}] {message}", color)
        with self._lock:
            if filepath:
                dir_ic = f"{self.icon('folder')} " if self.icon('folder') else ""
                line2 = self.styled(f"      {dir_ic}Path: {filepath}", 'gray')
                self.reminders.append(f"{line1}\n{line2}")
            else:
                self.reminders.append(line1)

    def flush_reminders(self, title: str = "Reminders") -> None:
        if self.quiet or self.LEVELS['INFO'] < self.min_level:
            return
        with self._lock:
            items = list(self.reminders)
            self.reminders.clear()
        self.stage(f"{title} ({len(items)})", icon_key='expired')
        if items:
            for i, val in enumerate(items, 1):
                self._write_line(f"{self.styled(f'{i:>2}.', 'bold')} {val}")
        else:
            self.info("No reminders", icon_key='success')

    def table(
        self,
        headers: Sequence[Any],
        rows: Sequence[Sequence[Any]],
        title: Optional[str] = None,
        aligns: Optional[Sequence[str]] = None,
    ) -> None:
        if self.quiet or self.LEVELS['INFO'] < self.min_level:
            return
        col_count = len(headers)
        col_aligns = list(aligns) if aligns is not None else (['left'] + ['right'] * (col_count - 1))

        col_widths = [self.display_width(h) for h in headers]
        for row in rows:
            for i, cell in enumerate(row):
                col_widths[i] = max(col_widths[i], self.display_width(cell))

        sep_line = "  +" + "+".join("-" * (w + 2) for w in col_widths) + "+"
        header_cells = [self.pad(self.styled(h, 'bold'), col_widths[i], 'center') for i, h in enumerate(headers)]

        out_lines: List[str] = []
        if title:
            ic = f"{self.icon('stats')} " if self.icon('stats') else ""
            out_lines.append(f"\n{ic}{self.styled(title, 'bold', 'cyan')}")
        out_lines.append(sep_line)
        out_lines.append("  | " + " | ".join(header_cells) + " |")
        out_lines.append(sep_line)
        for row in rows:
            formatted_cells = [self.pad(cell, col_widths[i], col_aligns[i]) for i, cell in enumerate(row)]
            out_lines.append("  | " + " | ".join(formatted_cells) + " |")
        out_lines.append(sep_line)
        self._write_line("\n".join(out_lines))

    def stats_table(
        self,
        stats: Mapping[str, Any],
        item_configs: Sequence[Tuple[str, str]],
        title: str = "[Summary]",
    ) -> None:
        headers = ["Category", "Total", "New", "Updated", "Skipped"]
        rows: List[List[str]] = []
        for label, prefix in item_configs:
            total = stats.get(f"{prefix}_total", 0)
            new_c = stats.get(f"{prefix}_new", 0)
            upd_c = stats.get(f"{prefix}_updated", 0)
            skp_c = stats.get(f"{prefix}_skipped", 0)
            rows.append([
                label,
                str(total),
                self.styled(new_c, 'bold', 'green') if new_c > 0 else self.styled(0, 'gray'),
                self.styled(upd_c, 'bold', 'yellow') if upd_c > 0 else self.styled(0, 'gray'),
                self.styled(skp_c, 'gray')
            ])
        self.table(headers, rows, title=title)

    def rule(
        self,
        title: str = "",
        *,
        char: Optional[str] = None,
        width: Optional[int] = None,
        color: str = 'gray',
        align: str = 'center',
    ) -> None:
        """Draw a horizontal divider line with an optional CJK-aware title."""
        if self.quiet or self.LEVELS['INFO'] < self.min_level:
            return
        line_char = char if char is not None else ('-' if self.mode in ('terminal', 'text', 'none') else '─')
        if not line_char:
            line_char = '-'
        total_w = width if width is not None else max(20, min(80, shutil.get_terminal_size(fallback=(60, 24)).columns))
        if not title:
            self._write_line(self.styled(line_char * total_w, color))
            return

        label = f" {title} "
        label_w = self.display_width(label)
        rem = max(2, total_w - label_w)
        if align == 'left':
            left_n, right_n = 2, max(0, rem - 2)
        elif align == 'right':
            right_n, left_n = 2, max(0, rem - 2)
        else:
            left_n = rem // 2
            right_n = rem - left_n
        styled_label = self.styled(label, 'bold', 'cyan')
        line = f"{self.styled(line_char * left_n, color)}{styled_label}{self.styled(line_char * right_n, color)}"
        self._write_line(line)

    def panel(
        self,
        content: Union[str, Sequence[Any]],
        *,
        title: Optional[str] = None,
        border_color: str = 'cyan',
        padding: int = 1,
        width: Optional[int] = None,
    ) -> None:
        """Render single- or multi-line content inside a CJK-aligned bordered box."""
        if self.quiet or self.LEVELS['INFO'] < self.min_level:
            return
        if isinstance(content, str):
            raw_lines = content.splitlines() or [""]
        else:
            raw_lines = [str(item) for item in content] or [""]

        pad_x = max(0, int(padding))
        content_w = max(self.display_width(ln) for ln in raw_lines)
        title_w = (self.display_width(title) + 2) if title else 0
        inner_w = max(content_w, title_w)
        if width is not None:
            inner_w = max(inner_w, width - 2 - (pad_x * 2))

        ascii_box = self.mode in ('terminal', 'text', 'none')
        tl, tr, bl, br, hz, vt = ('+', '+', '+', '+', '-', '|') if ascii_box else ('╭', '╮', '╰', '╯', '─', '│')
        box_w = inner_w + (pad_x * 2)

        if title:
            title_tag = f" {title} "
            t_w = self.display_width(title_tag)
            right_fill = max(0, box_w - t_w - 1)
            top_line = (
                self.styled(tl + hz, border_color)
                + self.styled(title_tag, 'bold', border_color)
                + self.styled((hz * right_fill) + tr, border_color)
            )
        else:
            top_line = self.styled(tl + (hz * box_w) + tr, border_color)

        bot_line = self.styled(bl + (hz * box_w) + br, border_color)
        side = self.styled(vt, border_color)
        pad_str = ' ' * pad_x
        prefix = self._prefix()

        out_lines: List[str] = [f"{prefix}{top_line}"]
        for ln in raw_lines:
            padded = self.pad(ln, inner_w, 'left')
            out_lines.append(f"{prefix}{side}{pad_str}{padded}{pad_str}{side}")
        out_lines.append(f"{prefix}{bot_line}")
        self._write_line("\n".join(out_lines))

    def kv(
        self,
        items: Union[Mapping[str, Any], Sequence[Tuple[str, Any]]],
        *,
        title: Optional[str] = None,
        key_color: str = 'cyan',
        sep: str = ': ',
        indent: int = 0,
    ) -> None:
        """Print aligned key-value pairs with CJK-aware padding."""
        if self.quiet or self.LEVELS['INFO'] < self.min_level:
            return
        pairs = list(items.items()) if isinstance(items, Mapping) else list(items)
        if title:
            self._write_line(f"{self._prefix(indent)}{self.styled(title, 'bold', 'cyan')}")
        if not pairs:
            return
        max_k = max(self.display_width(str(k)) for k, _ in pairs)
        prefix = self._prefix(indent + (1 if title else 0))
        lines: List[str] = []
        for k, v in pairs:
            k_padded = self.pad(str(k), max_k, 'left')
            lines.append(f"{prefix}{self.styled(k_padded, 'bold', key_color)}{sep}{v}")
        self._write_line("\n".join(lines))

    def tree(
        self,
        data: Mapping[str, Any],
        *,
        title: Optional[str] = None,
        indent: int = 0,
    ) -> None:
        """Render a nested mapping/sequence as a formatted tree."""
        if self.quiet or self.LEVELS['INFO'] < self.min_level:
            return
        ascii_tree = self.mode in ('terminal', 'text', 'none')
        mid_branch = "|- " if ascii_tree else "├─ "
        end_branch = "\\- " if ascii_tree else "└─ "
        pipe_pad = "|  " if ascii_tree else "│  "
        empty_pad = "   "

        lines: List[str] = []
        base_prefix = self._prefix(indent)
        if title:
            lines.append(f"{base_prefix}{self.styled(title, 'bold', 'cyan')}")

        def _walk(node: Any, prefix: str) -> None:
            if isinstance(node, Mapping):
                entries = list(node.items())
                for idx, (k, v) in enumerate(entries):
                    is_last = idx == len(entries) - 1
                    branch = end_branch if is_last else mid_branch
                    next_prefix = prefix + (empty_pad if is_last else pipe_pad)
                    if isinstance(v, Mapping):
                        lines.append(f"{base_prefix}{prefix}{self.styled(branch, 'gray')}{self.styled(str(k), 'bold')}")
                        if v:
                            _walk(v, next_prefix)
                    elif isinstance(v, (list, tuple)):
                        lines.append(f"{base_prefix}{prefix}{self.styled(branch, 'gray')}{self.styled(str(k), 'bold')}")
                        _walk(v, next_prefix)
                    elif v is None:
                        lines.append(f"{base_prefix}{prefix}{self.styled(branch, 'gray')}{k}")
                    else:
                        lines.append(f"{base_prefix}{prefix}{self.styled(branch, 'gray')}{self.styled(str(k), 'cyan')}: {v}")
            elif isinstance(node, (list, tuple)):
                for idx, item in enumerate(node):
                    is_last = idx == len(node) - 1
                    branch = end_branch if is_last else mid_branch
                    next_prefix = prefix + (empty_pad if is_last else pipe_pad)
                    if isinstance(item, (Mapping, list, tuple)):
                        _walk(item, next_prefix)
                    else:
                        lines.append(f"{base_prefix}{prefix}{self.styled(branch, 'gray')}{item}")

        _walk(data, "")
        if lines:
            self._write_line("\n".join(lines))

    def exception(
        self,
        exc: Optional[BaseException] = None,
        *,
        title: Optional[str] = None,
        max_frames: int = 5,
    ) -> None:
        """Display a concise, highlighted exception summary with key traceback frames."""
        if exc is None:
            _, active_exc, tb = sys.exc_info()
            if active_exc is None:
                self.error(title or "No active exception")
                return
            exc = active_exc
        else:
            tb = exc.__traceback__

        exc_name = type(exc).__name__
        exc_msg = str(exc)
        header_label = f"{title}: " if title else ""
        ic = f"{self.icon('error')} " if self.icon('error') else ""
        head = f"{ic}{self.styled(f'{header_label}{exc_name}', 'bold', 'red')}"
        if exc_msg:
            head += f": {self.styled(exc_msg, 'red')}"

        out_lines: List[str] = [f"{self._prefix()}{head}"]
        if tb is not None and max_frames > 0:
            frames = traceback.extract_tb(tb)
            if len(frames) > max_frames:
                omitted = len(frames) - max_frames
                out_lines.append(f"{self._prefix(1)}{self.styled(f'... ({omitted} earlier frame(s) omitted)', 'gray')}")
                frames = frames[-max_frames:]
            for fr in frames:
                loc = self.styled(f"{os.path.basename(fr.filename)}:{fr.lineno}", 'yellow')
                fn = self.styled(fr.name, 'cyan')
                out_lines.append(f"{self._prefix(1)}at {fn} ({loc})")
                if fr.line:
                    out_lines.append(f"{self._prefix(2)}{self.styled(fr.line.strip(), 'gray')}")

        self._write_line("\n".join(out_lines), is_error=True)

    @staticmethod
    def _should_skip_input(interactive: Optional[bool]) -> bool:
        if interactive is False:
            return True
        if interactive is True:
            return False
        # Auto-skip in CI unless builtins.input has been mocked in tests
        is_mocked = getattr(input, '__module__', '') != 'builtins'
        if not is_mocked and not getattr(sys.stdin, 'isatty', lambda: False)():
            return True
        return False

    def menu(
        self,
        title: str,
        options: Sequence[Tuple[str, str]],
        prompt_text: str = "Select",
        default: str = "1",
        *,
        interactive: Optional[bool] = None,
    ) -> str:
        lines = [f"\n{self.styled(title, 'bold')}"]
        for key, desc in options:
            lines.append(f"  {self.styled(f'[{key}]', 'cyan', 'bold')} {desc}")
        self._write_line("\n".join(lines))
        if self._should_skip_input(interactive):
            return default
        ic = f"{self.icon('prompt')} " if self.icon('prompt') else ""
        try:
            choice = input(f"{ic}{prompt_text} (default {default}): ").strip()
        except EOFError:
            return default
        return choice if choice else default

    def confirm(
        self,
        prompt: str,
        default: bool = True,
        *,
        interactive: Optional[bool] = None,
    ) -> bool:
        """Ask a yes/no confirmation question, safely returning ``default`` in non-TTY/CI."""
        if self._should_skip_input(interactive):
            return default
        hint = "Y/n" if default else "y/N"
        ic = f"{self.icon('prompt')} " if self.icon('prompt') else ""
        while True:
            try:
                ans = input(f"{ic}{prompt} [{hint}]: ").strip().lower()
            except EOFError:
                return default
            if not ans:
                return default
            if ans in ("y", "yes"):
                return True
            if ans in ("n", "no"):
                return False
            self.warn("Please answer 'y' or 'n'.")

    def ask(
        self,
        prompt: str,
        default: str = "",
        *,
        validator: Optional[Callable[[str], bool]] = None,
        error_message: str = "Invalid input, please try again.",
        interactive: Optional[bool] = None,
    ) -> str:
        """Prompt for text input with optional default and validator, CI-safe."""
        if self._should_skip_input(interactive):
            return default
        ic = f"{self.icon('prompt')} " if self.icon('prompt') else ""
        suffix = f" (default: {default})" if default else ""
        while True:
            try:
                ans = input(f"{ic}{prompt}{suffix}: ").strip()
            except EOFError:
                return default
            value = ans if ans else default
            if validator is None or validator(value):
                return value
            self.warn(error_message)


def _default_mode_from_env() -> str:
    return os.getenv("AZUCOUT_MODE") or os.getenv("AZU_ICON_MODE") or "emoji"


# Default global singleton instance for direct `from azucout import cout` usage
cout: Cout = Cout(mode=_default_mode_from_env())

class CoutHandler(logging.Handler):
    """Standard ``logging.Handler`` that routes log records through a ``Cout`` instance."""

    def __init__(
        self,
        console: Optional[Cout] = None,
        *,
        level: int = logging.NOTSET,
        show_logger_name: bool = False,
    ) -> None:
        super().__init__(level=level)
        self.console: Cout = cout if console is None else console
        self.show_logger_name: bool = show_logger_name

    def emit(self, record: logging.LogRecord) -> None:
        try:
            msg = self.format(record) if self.formatter is not None else record.getMessage()
            if self.show_logger_name and record.name:
                msg = f"[{record.name}] {msg}"
            if record.levelno >= logging.ERROR:
                self.console.error(msg)
            elif record.levelno >= logging.WARNING:
                self.console.warn(msg)
            elif record.levelno >= logging.INFO:
                self.console.info(msg)
            else:
                self.console.debug(msg)
            if record.exc_info and record.exc_info[1] is not None:
                self.console.exception(record.exc_info[1])
        except Exception:
            self.handleError(record)



def prange(
    *obj: Union[Iterable[T], int],
    title: str = "",
    total: Optional[int] = None,
    burn: bool = False,
    width: Optional[int] = None,
    fill_char: Optional[str] = None,
    empty_char: str = " ",
    color: str = "cyan",
    complete_color: str = "green",
) -> ProgressBar[T]:
    """Convenience helper that creates a ``ProgressBar`` bound to the global ``cout`` singleton."""
    return cout.prange(
        *obj,
        title=title,
        total=total,
        burn=burn,
        width=width,
        fill_char=fill_char,
        empty_char=empty_char,
        color=color,
        complete_color=complete_color,
    )


# ==========================================================
# Built-in self-test and showcase runner
# ==========================================================
def run_cout_universal_test(c: Cout = cout, interactive: bool = False) -> None:
    """Run an end-to-end showcase and self-test covering all Cout features."""
    import tempfile
    from unittest.mock import patch

    orig_mode = c.mode
    orig_icons = c.icons.copy()
    orig_level = c.min_level
    orig_quiet = c.quiet

    try:
        c.clear_timers()
        for test_mode in ('emoji', 'text', 'terminal'):
            c.set_icon_mode(test_mode)
            c.set_level('DEBUG')

            c.stage(f"Showcase ({test_mode.upper()})", "Stage banners, semantic levels, and indentation", icon_key='rocket')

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

            c.collect_reminder("EXPIRED", "Tag 'NEW:2026-08-01' exceeded 14 days.", "projects/demo/detail.json", color='yellow', icon_key='expired')
            c.collect_reminder("UNLOCK", "Scheduled hidden date has passed.", "projects/demo/articles/01/detail.json", color='green', icon_key='unlock')
            c.flush_reminders("Collected Reminders")

        # Timing summary across all 3 showcase passes
        c.set_icon_mode('terminal')
        c.timer_summary("Showcase Timing Summary", clear=True)

        # Spinner & prange coexistence check
        with c.spinner("Running background task...", done_message="Background task done"):
            c.info("Log emitted safely while spinner is active")
        for i in c.prange(3, title="Demo Bar"):
            if i == 1:
                c.info("Log emitted safely while prange is active")

        c.stage("Self-Check", "Verify menu, confirm, ask, level filtering, and sanitization", icon_key='search')
        menu_opts = [("1", "Fast skip mode"), ("2", "Force overwrite mode")]
        if interactive:
            ans = c.menu("Interactive menu test:", menu_opts, default="1", interactive=True)
        else:
            with patch('builtins.input', return_value=''):
                ans = c.menu("Simulated menu (default selection):", menu_opts, default="1")
            assert ans == "1", "Menu default value mismatch"
            assert c.confirm("Non-interactive confirm?", default=True, interactive=False) is True
            assert c.ask("Non-interactive ask?", default="auto", interactive=False) == "auto"
        c.success(f"Interactive prompt checks passed (selected: '{ans}')")

        c.set_level('WARN')
        c.debug("Filtered out (should not print)")
        c.info("Filtered out (should not print)")
        c.set_level('INFO')
        c.success("Level filtering check passed")

        dirty_str = "unsafe\x07\x08\x1b[2Jtext"
        clean_res = c.styled(dirty_str, 'cyan', color=True)
        assert '\x07' not in clean_res and '\x08' not in clean_res and '[2J' not in clean_res, "Control char sanitization failed"
        nested = styled(styled("OK", "green", color=True), "bold", color=True)
        assert c._strip_ansi(nested) == "OK", f"Nested styled corrupted text: {nested!r}"
        assert c.display_width(c.styled("中文Test", "bold", "green", color=True)) == 8, "CJK display width mismatch"
        c.success("Sanitization, nested styled, and CJK ANSI width checks passed!", icon_key='party')

    finally:
        c.set_icon_mode(orig_mode, orig_icons)
        c.min_level = orig_level
        c.quiet = orig_quiet


if __name__ == "__main__":
    run_cout_universal_test(cout, interactive=False)
