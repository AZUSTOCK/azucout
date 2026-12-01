from __future__ import annotations

import shutil
import threading
import time
from collections.abc import Iterable, Iterator
from typing import TYPE_CHECKING, Any, Generic, Optional, Sequence, Tuple, TypeVar, Union

if TYPE_CHECKING:
    from .cout import Cout

T = TypeVar("T")


class Spinner:
    """Thread-safe animated spinner that coordinates with ``Cout`` log output."""

    DEFAULT_FRAMES: Tuple[str, ...] = ("⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏")
    ASCII_FRAMES: Tuple[str, ...] = ("|", "/", "-", "\\")

    def __init__(
        self,
        console: "Cout",
        message: str = "Working...",
        *,
        frames: Optional[Sequence[str]] = None,
        interval: float = 0.08,
        color: str = "cyan",
        done_message: Optional[str] = None,
        fail_message: Optional[str] = None,
        persist: bool = True,
    ) -> None:
        self._console = console
        self.message = message
        self.interval = max(0.02, float(interval))
        self.color = color
        self.done_message = done_message
        self.fail_message = fail_message
        self.persist = persist

        if frames is not None:
            self.frames: Tuple[str, ...] = tuple(frames) or self.ASCII_FRAMES
        elif console.mode in ("terminal", "text", "none"):
            self.frames = self.ASCII_FRAMES
        else:
            self.frames = self.DEFAULT_FRAMES

        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._frame_idx = 0
        self._start_time = 0.0
        self._active = False
        self._is_tty = console._stream_is_tty()

    def _render_text(self) -> str:
        frame = self._console.styled(self.frames[self._frame_idx % len(self.frames)], "bold", self.color)
        prefix = self._console._prefix()
        return f"{prefix}{frame} {self.message}"

    def _draw_locked(self) -> None:
        if not self._active or not self._is_tty or self._console.quiet:
            return
        self._console._raw_write(f"\r\033[K{self._render_text()}")

    def _clear_locked(self) -> None:
        if not self._active or not self._is_tty:
            return
        self._console._raw_write("\r\033[K")

    def _run(self) -> None:
        while not self._stop_event.wait(self.interval):
            with self._console._lock:
                if not self._active:
                    break
                self._frame_idx += 1
                self._draw_locked()

    def update(self, message: str) -> None:
        """Update the spinner message while running."""
        with self._console._lock:
            self.message = message
            self._draw_locked()

    def start(self) -> "Spinner":
        with self._console._lock:
            self._start_time = time.perf_counter()
            self._active = True
            self._stop_event.clear()
            self._console._active_spinner = self
            if self._is_tty and not self._console.quiet:
                self._draw_locked()
                self._thread = threading.Thread(target=self._run, daemon=True)
                self._thread.start()
            elif not self._console.quiet:
                self._console._emit(f"{self._console.styled('...', 'gray')} {self.message}", "INFO")
        return self

    def stop(self, *, success: bool = True, message: Optional[str] = None) -> float:
        elapsed = max(0.0, time.perf_counter() - self._start_time) if self._start_time else 0.0
        self._stop_event.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=1.0)
        self._thread = None

        with self._console._lock:
            if self._is_tty:
                self._clear_locked()
            self._active = False
            if self._console._active_spinner is self:
                self._console._active_spinner = None

        if self.persist and not self._console.quiet:
            dur = self._console.format_duration(elapsed)
            if success:
                final_msg = message or self.done_message or self.message
                self._console.success(f"{final_msg} ({dur})")
            else:
                final_msg = message or self.fail_message or f"{self.message} (failed)"
                self._console.error(f"{final_msg} ({dur})")
        return elapsed

    def __enter__(self) -> "Spinner":
        return self.start()

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.stop(success=exc_type is None)


class ProgressBar(Generic[T]):
    """Lightweight, Python 3.9+ progress bar that coexists cleanly with ``Cout`` output."""

    def __init__(
        self,
        console: "Cout",
        *obj: Union[Iterable[T], int],
        title: str = "",
        total: Optional[int] = None,
        burn: bool = False,
        width: Optional[int] = None,
        fill_char: Optional[str] = None,
        empty_char: str = " ",
        color: str = "cyan",
        complete_color: str = "green",
    ) -> None:
        self._console = console
        self.title = title
        self.burn = burn
        self.fixed_width = width
        self.color = color
        self.complete_color = complete_color
        self.empty_char = empty_char
        if fill_char is not None:
            self.fill_char = fill_char
        elif console.mode in ("terminal", "text", "none"):
            self.fill_char = "#"
        else:
            self.fill_char = "━"

        self.current: int = 0
        self.total: Optional[int] = total
        self._iterator: Optional[Iterator[Any]] = None
        self._closed: bool = False
        self._active: bool = False
        self._start_time: float = time.perf_counter()
        self._is_tty: bool = console._stream_is_tty()
        self._last_non_tty_pct: int = -1

        if len(obj) == 0:
            if total is None:
                self.total = 1
            self._iterator = iter(range(self.total))
        elif len(obj) == 1:
            first = obj[0]
            if isinstance(first, int):
                self.total = max(0, first)
                self._iterator = iter(range(self.total))
            elif isinstance(first, Iterable):
                if self.total is None:
                    try:
                        self.total = len(first)  # type: ignore[arg-type]
                    except TypeError:
                        self.total = None
                self._iterator = iter(first)
            else:
                raise TypeError(f"prange expected an int or Iterable, got {type(first).__name__}")
        elif len(obj) in (2, 3):
            rng = range(int(obj[0]), int(obj[1]), int(obj[2]) if len(obj) == 3 else 1)  # type: ignore[arg-type]
            self.total = len(rng)
            self._iterator = iter(rng)
        else:
            raise TypeError(f"prange expected 0 to 3 positional arguments, got {len(obj)}")

        self._activate()

    def _activate(self) -> None:
        with self._console._lock:
            if not self._active:
                self._active = True
                self._console._active_bars.append(self)
                if self._is_tty and not self._console.quiet:
                    self._console._redraw_bars_locked(first_draw=True)

    def _format_line(self, depth: int = 0) -> str:
        prefix = self._console._prefix() + ("  " * depth)
        label = f"[{self.title}] " if self.title else ""
        elapsed = max(0.0, time.perf_counter() - self._start_time)
        dur = self._console.format_duration(elapsed)

        if self.total is None:
            return f"{prefix}{label}{self._console.styled(str(self.current), 'bold', self.color)} items ({dur})"

        total_safe = max(0, self.total)
        ratio = 1.0 if total_safe == 0 else min(1.0, max(0.0, self.current / total_safe))
        pct = f"{ratio * 100:5.1f}%"
        count_str = f"{self.current}/{total_safe}"
        tail = f" {self._console.styled(pct, 'yellow')} {count_str} ({dur})"

        if self.fixed_width is not None:
            bar_w = max(4, self.fixed_width)
        else:
            term_cols = shutil.get_terminal_size(fallback=(80, 24)).columns
            used = self._console.display_width(prefix + label + "[]" + tail)
            bar_w = max(10, min(40, term_cols - used - 2))

        filled = int(round(ratio * bar_w))
        empty = max(0, bar_w - filled)
        bar_color = self.complete_color if ratio >= 1.0 else self.color
        filled_part = self._console.styled(self.fill_char * filled, bar_color) if filled else ""
        empty_part = self.empty_char * empty
        return f"{prefix}{label}[{filled_part}{empty_part}]{tail}"

    def update(self, n: int = 1, *, title: Optional[str] = None) -> None:
        """Advance the progress bar by ``n`` steps."""
        with self._console._lock:
            if self._closed:
                return
            self.current += n
            if title is not None:
                self.title = title
            if self._console.quiet:
                return
            if self._is_tty:
                self._console._redraw_bars_locked()
            elif self.total:
                pct = int(min(100, (self.current / self.total) * 100))
                if pct >= self._last_non_tty_pct + 25 or self.current >= self.total:
                    self._last_non_tty_pct = pct
                    self._console._raw_write(self._format_line() + "\n", to_log=True)

    def close(self) -> None:
        """Finish and detach the progress bar from ``Cout``."""
        with self._console._lock:
            if self._closed:
                return
            self._closed = True
            if self._is_tty and self._active and not self._console.quiet:
                self._console._clear_bars_locked()
                final_line = self._format_line(depth=max(0, len(self._console._active_bars) - 1))
                if self in self._console._active_bars:
                    self._console._active_bars.remove(self)
                if not self.burn:
                    self._console._raw_write(final_line + "\n", to_log=True)
                self._console._redraw_bars_locked(first_draw=True)
            else:
                if self in self._console._active_bars:
                    self._console._active_bars.remove(self)
                if not self._is_tty and not self.burn and not self._console.quiet and self._last_non_tty_pct < 100:
                    self._console._raw_write(self._format_line() + "\n", to_log=True)
            self._active = False

    def __iter__(self) -> Iterator[T]:
        return self

    def __next__(self) -> T:
        if self._iterator is None or self._closed:
            raise StopIteration
        try:
            item = next(self._iterator)
        except StopIteration:
            self.close()
            raise
        self.update(1)
        return item

    def __enter__(self) -> "ProgressBar[T]":
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.close()
