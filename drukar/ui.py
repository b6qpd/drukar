"""Curses interface: typing, results, statistics and the settings menu.

Everything is drawn with text: box-drawing frames, braille charts and plain
numbers. Colors follow a "white phosphor" theme on the terminal's own
background, and the terminal's own cursor marks the next letter to type.
"""

from __future__ import annotations

import curses
import locale
import statistics
import time
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from . import __version__
from .charts import braille, nice_range, spread
from .config import COUNTS
from .engine import Word, canonical
from .session import Session, Summary, moving_average, overview
from .wordlists import LAYOUTS

Seg = Tuple[str, str]  # (text, style name)

MAX_WIDTH = 116
MIN_W, MIN_H = 44, 12
SEP: Seg = (" │ ", "line")

# --------------------------------------------------------------------- theme

# 256-color approximations of the desktop theme (#0b0b0b background).
_PALETTE_256 = {
    "dim": 247,     # #9a9a9a
    "gray": 243,    # #7a7a7a, second chart line
    "faint": 240,   # #5a5a5a
    "line": 239,    # #4d4d4d, frames
    "line2": 235,   # #262626, quiet separators
    "off": 235,     # unfilled progress segments
    "warn": 208,    # #ff7b2e
    "err": 203,     # #ff4d3d
    "shade1": 241,  # dimmed screen behind the menu
    "shade2": 238,
    "shade3": 235,
}
_PALETTE_16 = {
    "dim": 7, "gray": 8, "faint": 8, "line": 8, "line2": 8, "off": 8,
    "warn": 3, "err": 1, "shade1": 8, "shade2": 8, "shade3": 8,
}
_SHADE = {  # how each style looks on the dimmed screen behind the menu
    "text": "shade1", "bold": "shade1", "chip": "shade1", "under": "shade1",
    "dim": "shade2", "gray": "shade2", "faint": "shade2", "warn": "shade2",
    "err": "shade2", "err_under": "shade2", "warn_chip": "shade1", "err_chip": "shade1",
    "heat0": "shade2", "heat1": "shade2", "line": "shade3", "line2": "shade3",
    "off": "shade3", "sel": "shade1",
}


class Theme:
    def __init__(self) -> None:
        self.attrs: Dict[str, int] = {}
        color = curses.has_colors()
        if color:
            curses.start_color()
            try:
                curses.use_default_colors()
                default = -1
            except curses.error:
                default = curses.COLOR_BLACK
            colors = curses.COLORS
        else:
            colors, default = 0, 0
        bold, rev, ul, dim = curses.A_BOLD, curses.A_REVERSE, curses.A_UNDERLINE, curses.A_DIM
        if colors >= 16:
            palette = _PALETTE_256 if colors >= 256 else _PALETTE_16
            pairs: Dict[Tuple[int, int], int] = {}

            def pair(fg: int, bg: int = default) -> int:
                if (fg, bg) not in pairs:
                    curses.init_pair(len(pairs) + 1, fg, bg)
                    pairs[(fg, bg)] = curses.color_pair(len(pairs) + 1)
                return pairs[(fg, bg)]

            a = {name: pair(c) for name, c in palette.items()}
            sel_bg = 239 if colors >= 256 else 8
            heat0 = pair(default, 234) if colors >= 256 else 0
            heat1 = pair(default, 239) if colors >= 256 else pair(7, 8)
            text = 0
        else:  # 8 colors or monochrome: lean on attributes
            a = {}
            if colors >= 8:
                curses.init_pair(1, curses.COLOR_RED, default)
                curses.init_pair(2, curses.COLOR_YELLOW, default)
                err, warn = curses.color_pair(1), curses.color_pair(2)
            else:
                err, warn = bold, bold
            for name in ("dim", "gray", "faint", "line", "line2", "off", "shade1", "shade2", "shade3"):
                a[name] = dim
            a["warn"], a["err"] = warn, err
            sel_bg = None
            heat0, heat1 = 0, dim | rev
            text = 0
        self.attrs.update(a)
        self.attrs.update({
            "text": text,
            "bold": text | bold,
            "chip": text | rev,
            "under": text | ul,
            "err_under": a["err"] | ul,
            "warn_chip": a["warn"] | rev,
            "err_chip": a["err"] | rev,
            "heat0": heat0,
            "heat1": heat1,
            "sel": (pair(default, sel_bg) if sel_bg is not None else rev),
        })

    def attr(self, style: str, shaded: bool = False) -> int:
        if shaded:
            style = _SHADE.get(style, style)
        return self.attrs.get(style, 0)


# -------------------------------------------------------------------- canvas


class Canvas:
    """Clipped drawing on a curses window with named styles."""

    def __init__(self, win, theme: Theme):
        self.win = win
        self.theme = theme
        self.shaded = False
        self.cursor: Optional[Tuple[int, int]] = None

    @property
    def size(self) -> Tuple[int, int]:
        return self.win.getmaxyx()

    def put(self, y: int, x: int, text: str, style: str = "text") -> int:
        h, w = self.size
        if 0 <= y < h and x < w and text:
            if x < 0:
                text, x = text[-x:], 0
            text = text[: w - x]
            try:
                self.win.addstr(y, x, text, self.theme.attr(style, self.shaded))
            except curses.error:
                pass  # writing the bottom-right cell moves the cursor off screen
        return x + len(text)

    def segs(self, y: int, x: int, segs: Sequence[Seg]) -> int:
        for text, style in segs:
            x = self.put(y, x, text, style)
        return x

    def fill(self, y: int, x: int, h: int, w: int, style: str = "text") -> None:
        for row in range(y, y + h):
            self.put(row, x, " " * w, style)

    def box(self, y: int, x: int, h: int, w: int, title: str = "",
            right: Sequence[Seg] = (), clear: bool = False) -> None:
        if clear:
            self.fill(y, x, h, w)
        self.put(y, x, "┌" + "─" * (w - 2) + "┐", "line")
        for row in range(y + 1, y + h - 1):
            self.put(row, x, "│", "line")
            self.put(row, x + w - 1, "│", "line")
        self.put(y + h - 1, x, "└" + "─" * (w - 2) + "┘", "line")
        if title:
            self.put(y, x + 2, f"┤ {title} ├", "text")
        if right:
            width = seg_len(right) + 2
            if width + len(title) + 8 <= w:
                self.segs(y, x + w - 3 - width, [(" ", "text"), *right, (" ", "text")])


def seg_len(segs: Sequence[Seg]) -> int:
    return sum(len(t) for t, _ in segs)


def fit(segs: Sequence[Seg], width: int) -> List[Seg]:
    """Cut segments to `width` columns."""
    out, left = [], width
    for text, style in segs:
        if left <= 0:
            break
        out.append((text[:left], style))
        left -= len(text)
    return out


def chip(text: str, on: bool) -> Seg:
    """A setting value: inverted when active, padded so it never touches a neighbour."""
    return (f" {text} ", "chip" if on else "dim")


def key_hint(key: str, label: str) -> List[Seg]:
    return [("[", "line"), (f" {key} ", "dim"), ("]", "line"), (f" {label}", "dim")]


def stack(top: int, bottom: int, items: Sequence[Optional[int]]) -> List[int]:
    """Y of each item laid out top to bottom; None entries share the free space."""
    fixed = sum(h for h in items if h is not None)
    flex = sum(1 for h in items if h is None)
    free = max(0, bottom - top - fixed)
    ys, y, k = [], top, 0
    for h in items:
        ys.append(y)
        if h is None:
            share = free * (k + 1) // flex - free * k // flex if flex else 0
            y += share
            k += 1
        else:
            y += h
    return ys


def fmt_duration(seconds: float) -> str:
    seconds = int(round(seconds))
    if seconds < 60:
        return f"{seconds} s"
    minutes = seconds // 60
    if minutes < 60:
        return f"{minutes} min"
    return f"{minutes // 60} h {minutes % 60} min"


def plural(n: int, word: str) -> str:
    return f"{n} {word}" + ("" if n == 1 else "s")


# ------------------------------------------------------------- text layout


def word_width(w: Word) -> int:
    return max(len(w.target), len(w.typed))


def wrap(words: Sequence[Word], width: int, upto: int) -> List[List[int]]:
    """Split word indices 0..upto into lines that fit `width` columns."""
    lines: List[List[int]] = [[]]
    used = 0
    for i in range(min(upto, len(words))):
        ww = word_width(words[i])
        need = ww if not lines[-1] else used + 1 + ww
        if lines[-1] and need > width:
            lines.append([i])
            used = ww
        else:
            lines[-1].append(i)
            used = need
    return lines


def word_segs(w: Word, current: bool) -> List[Seg]:
    """Letters of one word: done, wrong (red), extra (orange) or still to type."""
    if not current and not w.submitted and not w.typed:
        return [(w.target, "dim")]
    wrong = w.submitted and not w.correct
    out: List[Seg] = []
    for i in range(word_width(w)):
        if i < len(w.target):
            ch = w.target[i]
            if i < len(w.typed):
                style = "text" if canonical(w.typed[i]) == canonical(ch) else "err"
            else:
                style = "dim"
        else:
            ch, style = w.typed[i], "warn"
        if wrong:
            style = {"text": "under", "err": "err_under"}.get(style, style)
        out.append((ch, style))
    return out


# ----------------------------------------------------------------- the app


class App:
    def __init__(self, session: Session, clock: Callable[[], float] = time.monotonic):
        self.session = session
        self.clock = clock
        self.screen = "typing"  # typing | results | stats
        self.back_to = "typing"
        self.summary: Optional[Summary] = None
        self.menu_open = False
        self.menu_sel = 0
        self.menu_filter = ""
        self.confirm_reset = False
        self.running = True
        self.latin = latin_map()

    # ------------------------------------------------------------- loop
    def run(self, stdscr) -> None:
        curses.raw()
        curses.noecho()
        stdscr.keypad(True)
        try:
            curses.set_escdelay(25)
        except (AttributeError, curses.error):
            pass
        self.canvas = Canvas(stdscr, Theme())
        while self.running:
            now = self.clock()
            test = self.session.test
            test.tick(now)
            if self.screen == "typing" and test.finished:
                self.summary = self.session.finish()
                self.screen = "results"
            self.draw(now)
            running = test.started and not test.finished and self.screen == "typing"
            stdscr.timeout(100 if running else 500)
            try:
                key = stdscr.get_wch()
            except curses.error:
                continue
            except KeyboardInterrupt:
                key = "\x03"
            if key == "\x1b":  # alt+key arrives as escape followed by the key
                stdscr.timeout(0)
                try:
                    nxt = stdscr.get_wch()
                except curses.error:
                    nxt = None
                if nxt in ("\x7f", curses.KEY_BACKSPACE):
                    key = "alt-backspace"
                elif nxt in ("[", "O"):  # an escape sequence curses did not decode
                    key = self.read_sequence(stdscr)
                    if key is None:
                        continue
                elif nxt is not None:
                    continue
            self.handle(key, self.clock())
        self.session.abandon()

    @staticmethod
    def read_sequence(stdscr):
        """Finish reading a CSI/SS3 sequence; arrows map to curses keys."""
        tail = ""
        for _ in range(16):
            try:
                ch = stdscr.get_wch()
            except curses.error:
                break
            if not isinstance(ch, str):
                break
            tail += ch
            if "@" <= ch <= "~":
                break
        arrows = {"A": curses.KEY_UP, "B": curses.KEY_DOWN, "C": curses.KEY_RIGHT, "D": curses.KEY_LEFT}
        return arrows.get(tail[-1:]) if tail else None

    def handle(self, key, now: float) -> None:
        if key == "\x03":
            self.running = False
        elif key == curses.KEY_RESIZE:
            curses.update_lines_cols()
        elif self.menu_open:
            self.menu_key(key)
        elif self.screen == "typing":
            self.typing_key(key, now)
        elif self.screen == "results":
            self.results_key(key)
        else:
            self.stats_key(key)

    def hotkey(self, key) -> Optional[str]:
        """Letter keys work in any keyboard layout: к on the r key means r."""
        if isinstance(key, str) and len(key) == 1:
            return self.latin.get(key.lower(), key.lower())
        return None

    def typing_key(self, key, now: float) -> None:
        test = self.session.test
        if key == "\t" or key == curses.KEY_BTAB:
            self.session.new_test()
        elif key == "\x1b":
            self.open_menu()
        elif key in ("\x7f", curses.KEY_BACKSPACE):
            test.backspace(now)
        elif key in ("\x08", "\x17", "alt-backspace"):  # ctrl+backspace, ctrl+w
            test.delete_word(now)
        elif key == " ":
            test.space(now)
        elif isinstance(key, str) and key.isprintable():
            test.type_char(key, now)

    def results_key(self, key) -> None:
        k = self.hotkey(key)
        if key in ("\n", "\r", "\t", curses.KEY_ENTER, curses.KEY_BTAB):
            self.start(repeat=False)
        elif k == "r":
            self.start(repeat=True)
        elif k == "s":
            self.open_stats()
        elif key == "\x1b":
            self.open_menu()

    def stats_key(self, key) -> None:
        if key == "\t":
            self.start(repeat=False)
        elif key in (curses.KEY_LEFT, curses.KEY_RIGHT):
            self.session.change("language", -1 if key == curses.KEY_LEFT else 1)
            self.back_to = "typing"
        elif key in ("\x1b", "\n", "\r", curses.KEY_ENTER) or self.hotkey(key) == "q":
            self.screen = self.back_to

    def start(self, repeat: bool) -> None:
        self.session.new_test(repeat=repeat)
        self.screen = "typing"

    def open_stats(self) -> None:
        if self.screen != "stats":
            self.back_to = self.screen
        self.screen = "stats"

    # ------------------------------------------------------------- menu
    def menu_items(self) -> List[Tuple[str, str, str]]:
        """(id, label, value) of every menu row."""
        s = self.session.settings
        onoff = lambda v: "on" if v else "off"
        return [
            ("mode", "mode", s.mode),
            ("count", "time" if s.mode == "time" else "words", str(s.limit)),
            ("language", "language", s.language),
            ("punctuation", "punctuation", onoff(s.punctuation)),
            ("numbers", "numbers", onoff(s.numbers)),
            ("adaptive", "adaptive", s.adaptive),
            ("stats", "statistics", "s"),
            ("reset", "reset statistics", s.language),
            ("quit", "quit", "ctrl+c"),
        ]

    def visible_items(self) -> List[Tuple[str, str, str]]:
        f = self.menu_filter.lower()
        return [it for it in self.menu_items() if f in it[1]]

    def open_menu(self) -> None:
        self.menu_open = True
        self.menu_filter = ""
        self.menu_sel = 0
        self.confirm_reset = False

    def menu_key(self, key) -> None:
        items = self.visible_items()
        if key == "\x1b":
            self.menu_open = False
            return
        if key in (curses.KEY_UP, "\x10"):
            self.menu_sel = max(0, self.menu_sel - 1)
            self.confirm_reset = False
            return
        if key in (curses.KEY_DOWN, "\x0e"):
            self.menu_sel = min(len(items) - 1, self.menu_sel + 1)
            self.confirm_reset = False
            return
        if key in ("\x7f", curses.KEY_BACKSPACE, "\x08"):
            self.menu_filter = self.menu_filter[:-1]
            self.menu_sel = 0
            return
        if isinstance(key, str) and key.isprintable() and key != " ":
            self.menu_filter += self.latin.get(key.lower(), key.lower())
            self.menu_sel = 0
            self.confirm_reset = False
            return
        if not items:
            return
        self.menu_sel = min(self.menu_sel, len(items) - 1)
        item = items[self.menu_sel][0]
        cyclable = item in ("mode", "count", "language", "punctuation", "numbers", "adaptive")
        if key in (curses.KEY_LEFT, curses.KEY_RIGHT) and cyclable:
            self.change(item, -1 if key == curses.KEY_LEFT else 1)
        elif key in ("\n", "\r", " ", curses.KEY_ENTER):
            if cyclable:
                self.change(item, 1)
            elif item == "stats":
                self.menu_open = False
                self.open_stats()
            elif item == "reset":
                if self.confirm_reset:
                    self.session.reset_stats()
                    self.confirm_reset = False
                    self.menu_open = False
                    self.screen = "typing"
                else:
                    self.confirm_reset = True
            elif item == "quit":
                self.running = False

    def change(self, item: str, step: int) -> None:
        self.session.change(item, step)
        if self.screen == "results":
            self.screen = "typing"
        self.back_to = "typing"

    # ------------------------------------------------------------- draw
    def draw(self, now: float) -> None:
        c = self.canvas
        c.win.erase()
        c.cursor = None
        c.shaded = self.menu_open
        h, w = c.size
        if h < MIN_H or w < MIN_W:
            msg = f"terminal too small: {w}×{h}, need {MIN_W}×{MIN_H}"
            c.put(h // 2, max(0, (w - len(msg)) // 2), msg[:w], "dim")
        else:
            cw = min(w - (4 if w >= 60 else 2), MAX_WIDTH)
            x0 = (w - cw) // 2
            if self.screen == "typing":
                self.draw_typing(x0, cw, h, now)
            elif self.screen == "results":
                self.draw_results(x0, cw, h)
            else:
                self.draw_stats(x0, cw, h)
            c.shaded = False
            if self.menu_open:
                c.cursor = None
                self.draw_menu(h, w)
        try:
            if c.cursor:
                curses.curs_set(1)
                c.win.move(*c.cursor)
            else:
                curses.curs_set(0)
        except curses.error:
            pass
        c.win.refresh()

    def config_segs(self, width: int) -> List[Seg]:
        s = self.session.settings
        groups = [
            [chip("punctuation", s.punctuation), chip("numbers", s.numbers)],
            [chip("time", s.mode == "time"), chip("words", s.mode == "words")],
            [chip(str(n), n == s.limit) for n in COUNTS[s.mode]],
            [(" adaptive", "dim"), (" ", "dim"), chip(s.adaptive, True)],
        ]
        while groups:
            out: List[Seg] = []
            for i, g in enumerate(groups):
                if i:
                    out.append(("│", "line"))
                out.extend(g)
            if seg_len(out) <= width:
                return out
            groups.pop(0)
        return []

    def draw_header(self, y: int, x0: int, cw: int, right: Sequence[Seg]) -> None:
        c = self.canvas
        c.put(y, x0, "drukar", "bold")
        right = right if seg_len(right) <= cw - 8 else []
        c.segs(y, x0 + cw - seg_len(right), right)

    def draw_footer(self, h: int, x0: int, cw: int, hints: Sequence[Tuple[str, str]],
                    status: Sequence[Seg]) -> None:
        c = self.canvas
        segs: List[Seg] = []
        for i, (k, label) in enumerate(hints):
            if i:
                segs.append(("    ", "dim"))
            segs.extend(key_hint(k, label))
        if seg_len(segs) <= cw:
            c.segs(h - 3, x0 + (cw - seg_len(segs)) // 2, segs)
        c.put(h - 2, x0, "─" * cw, "line2")
        version = f"v{__version__}"
        status = list(status)
        while status and seg_len(status) > cw - len(version) - 2:
            status.pop()
            while status and status[-1] == SEP:
                status.pop()
        c.segs(h - 1, x0, status)
        c.put(h - 1, x0 + cw - len(version), version, "dim")

    def status_segs(self, extra: Sequence[Seg] = ()) -> List[Seg]:
        s = self.session.settings
        segs: List[Seg] = [(s.language, "dim"), SEP, (f"{s.mode} {s.limit}", "dim")]
        return segs + list(extra)

    # ---------------------------------------------------------- typing
    def draw_typing(self, x0: int, cw: int, h: int, now: float) -> None:
        c, session = self.canvas, self.session
        test, s = session.test, session.settings
        self.draw_header(0, x0, cw, self.config_segs(cw - 10))
        weak_count = session.store.weak_word_count(session.language)
        self.draw_footer(
            h, x0, cw,
            [("tab", "restart"), ("esc", "menu"), ("ctrl+c", "quit")],
            self.status_segs([SEP, (f"adaptive {s.adaptive}", "dim"), SEP, (plural(weak_count, "weak word"), "dim")]),
        )
        area_top, area_bottom = 1, h - 3
        room = area_bottom - area_top
        # prefer airy text lines, then keep the panels, then drop extras
        roomy = room >= 9 + 2 + 2 + 3 + 2
        box_h = 9 if roomy else 5
        show_panels = room >= box_h + 2 + 2 + 3 + 2
        show_progress = room >= box_h + 2 + 2
        items: List[Optional[int]] = [None, box_h]
        if show_progress:
            items += [1, 1]
        if show_panels:
            items += [2, 3]
        items.append(None)
        ys = stack(area_top, area_bottom, items)
        box_y = ys[1]

        # text frame: three lines, the current one in the middle once typing moves on
        if test.mode == "time":
            title = f"time {test.progress_label(now)}"
        else:
            title = f"words {test.progress_label(now)}"
        c.box(box_y, x0, box_h, cw, title, [(session.language, "dim")])
        inner = cw - 6
        lines = wrap(test.words, inner, len(test.words))
        cur_line = next(i for i, ln in enumerate(lines) if test.idx in ln or (ln and ln[-1] >= test.idx))
        top = max(0, cur_line - 1)
        step = 2 if roomy else 1
        for n, line in enumerate(lines[top: top + 3]):
            y = box_y + (2 if roomy else 1) + n * step
            x = x0 + 3
            for i in line:
                word = test.words[i]
                current = i == test.idx
                if current:
                    c.cursor = (y, x + len(word.typed))
                x = c.segs(y, x, word_segs(word, current)) + 1

        if show_progress:
            y = ys[3]
            pct = self.progress(now)
            label = f"  {round(pct * 100):>3}%"
            n = cw - 2 - len(label)
            filled = round(pct * n)
            c.segs(y, x0, [("▕", "line"), ("▌" * filled, "text"), ("▌" * (n - filled), "off"),
                           ("▏", "line"), (label, "dim")])
        if show_panels:
            self.draw_panels(ys[5], x0, cw, now)

    def progress(self, now: float) -> float:
        test = self.session.test
        if test.mode == "time":
            return min(1.0, test.elapsed(now) / test.limit)
        done = sum(1 for w in test.words if w.submitted)
        return done / max(1, len(test.words))

    def draw_panels(self, y: int, x0: int, cw: int, now: float) -> None:
        c, session = self.canvas, self.session
        test = session.test
        if test.started:
            res = test.results() if test.keystrokes else None
            # results() measure up to the last key; the live number keeps ticking
            elapsed = max(test.elapsed(now), 0.001)
            wpm = f"{res.wpm * res.duration / max(elapsed, res.duration):.0f}" if res else "0"
            acc = f"{res.accuracy:.0f}%" if res else "–"
        else:
            wpm, acc = "–", "–%"
        secs = int(test.elapsed(now))
        live = [(wpm, "bold"), (" wpm", "dim"), ("   ", "text"), (acc, "bold"), (" acc", "dim"),
                ("   ", "text"), (f"{secs // 60}:{secs % 60:02d}", "bold")]
        live_w = max(28, seg_len(live) + 6)

        keys = session.store.weak_keys(session.language, 3)
        key_segs: List[Seg] = []
        for ch, rate in keys:
            if key_segs:
                key_segs.append(("  ", "text"))
            key_segs += [(f" {ch} ", "err_chip" if rate >= 0.1 else "warn_chip"), (f" {rate * 100:.0f}%", "dim")]
        if not key_segs:
            key_segs = [("not enough data", "dim")]
        keys_w = seg_len(key_segs) + 6

        weak_w = cw - live_w - keys_w - 4
        if weak_w < 24:
            keys_w, weak_w = 0, cw - live_w - 2
        c.box(y, x0, 3, live_w, "live")
        c.segs(y + 1, x0 + 3, live)

        wx = x0 + live_w + 2
        weak = session.weak_in_test(12)
        c.box(y, wx, 3, weak_w, "weak words in this test", [(str(len(weak)), "dim")] if weak else ())
        if session.settings.adaptive == "off":
            words = [("adaptive is off", "dim")]
        elif not weak:
            words = [("none yet", "dim")]
        else:
            words = []
            for word, weight in weak:
                part = [(word, "text"), (f" ×{weight:.1f}", "dim")]
                if seg_len(words) + seg_len(part) + 2 > weak_w - 6:
                    break
                words += ([("  ", "text")] if words else []) + part
        c.segs(y + 1, wx + 3, fit(words, weak_w - 6))

        if keys_w:
            kx = x0 + cw - keys_w
            c.box(y, kx, 3, keys_w, "weak keys")
            c.segs(y + 1, kx + 3, key_segs)

    # ---------------------------------------------------------- results
    def draw_results(self, x0: int, cw: int, h: int) -> None:
        summary = self.summary
        if summary is None:
            self.screen = "typing"
            return
        res = summary.results
        self.draw_header(0, x0, cw, self.config_segs(cw - 10))
        self.draw_footer(
            h, x0, cw,
            [("enter", "next test"), ("r", "repeat"), ("s", "stats"), ("esc", "menu")],
            self.status_segs([SEP, (f"test {summary.test_number}", "dim")] if summary.recorded else []),
        )
        room = h - 4
        bottom_h = 5 if room >= 4 + 1 + 6 + 1 + 5 + 1 else 0
        chart_rows = max(2, min(8, room - 4 - 1 - 4 - (bottom_h + 1 if bottom_h else 0) - 1))
        chart_h = chart_rows + 4
        show_chart = room >= 4 + 1 + chart_h
        items: List[Optional[int]] = [None, 4]
        if show_chart:
            items += [1, chart_h]
        if bottom_h:
            items += [1, bottom_h]
        items.append(None)
        ys = stack(1, h - 3, items)

        # tiles
        if summary.recent_avg is not None:
            diff = res.wpm - summary.recent_avg
            wpm_sub = f"{diff:+.0f} vs last 10"
        else:
            wpm_sub = "first test"
        raws = [smp.raw for smp in res.samples]
        spread_wpm = statistics.pstdev(raws) if len(raws) > 1 else 0.0
        tiles = [
            ("wpm", f"{res.wpm:.0f}", wpm_sub, [("best", "chip")] if summary.is_best else []),
            ("acc", f"{res.accuracy:.0f}%", plural(summary.mistakes, "mistake") if summary.mistakes else "no mistakes", []),
            ("raw", f"{res.raw:.0f}", "with mistakes", []),
            ("consistency", f"{res.consistency:.0f}%", f"± {spread_wpm:.0f} wpm", []),
        ]
        self.draw_tiles(ys[1], x0, cw, tiles)

        if show_chart:
            wpm = [smp.wpm for smp in res.samples]
            errors = [smp.errors for smp in res.samples]
            legend = [("⣀⡠", "text"), (" wpm  ", "dim"), ("⣀⡠", "gray"), (" raw  ", "dim"),
                      ("×", "err"), (" errors", "dim")]
            ticks = [f"{i + 1}s" for i in range(len(wpm))]
            self.draw_chart(ys[3], x0, cw, chart_rows, "speed", legend, [raws, wpm], ticks, errors)

        if bottom_h:
            y = ys[-2]
            half = (cw - 2) // 2
            self.draw_details(y, x0, half, res)
            self.draw_mistyped(y, x0 + half + 2, cw - half - 2, summary)

    def draw_tiles(self, y: int, x0: int, cw: int, tiles) -> None:
        c = self.canvas
        n = len(tiles)
        tw = (cw - 2 * (n - 1)) // n
        for i, (title, value, sub, right) in enumerate(tiles):
            x = x0 + i * (tw + 2)
            width = tw if i < n - 1 else cw - (n - 1) * (tw + 2)
            c.box(y, x, 4, width, title, right)
            c.put(y + 1, x + 3, value, "bold")
            c.put(y + 2, x + 3, sub[: width - 6], "dim")

    def draw_chart(self, y: int, x0: int, cw: int, rows: int, title: str, legend: Sequence[Seg],
                   series: List[List[float]], ticks: List[str],
                   errors: Optional[List[int]] = None, empty: str = "") -> None:
        c = self.canvas
        height = rows + 2 + (1 if errors is not None else 0) + 1
        c.box(y, x0, height, cw, title, legend)
        if not series or len(series[-1]) < 2:
            c.put(y + 1 + rows // 2, x0 + 3, empty or "not enough data yet", "dim")
            return
        lo, hi = nice_range([v for sr in series for v in sr])
        cols = cw - 6 - 5
        plot = braille(series, cols, rows, lo, hi)
        styles = {0: "gray", 1: "text"}
        labels = {0: hi, rows // 2: (lo + hi) / 2, rows - 1: lo}
        for r, cells in enumerate(plot):
            yy = y + 1 + r
            label = f"{labels[r]:>3.0f}" if r in labels else "   "
            x = c.put(yy, x0 + 3, label + "  ", "dim")
            for ch, owner in cells:
                x = c.put(yy, x, ch, styles.get(owner, "text") if owner is not None else "text")
        yy = y + 1 + rows
        xs = spread(len(series[-1]), cols)
        if errors is not None:
            row = [" "] * cols
            for col, e in zip(xs, errors):
                if e:
                    row[col] = "×"
            c.put(yy, x0 + 3, "err  ", "dim")
            c.put(yy, x0 + 8, "".join(row), "err")
            yy += 1
        row = [" "] * cols
        count = len(ticks)
        picks = sorted({round(k * (count - 1) / 5) for k in range(6)}) if count > 6 else range(count)
        last_end = -1
        for i in picks:
            label = ticks[i]
            col = min(xs[i], cols - len(label))
            if col <= last_end:
                continue
            row[col: col + len(label)] = list(label)
            last_end = col + len(label)
        c.put(yy, x0 + 8, "".join(row), "dim")

    def draw_details(self, y: int, x: int, w: int, res) -> None:
        c, s = self.canvas, self.session.settings
        c.box(y, x, 5, w, "details")
        kind = f"{s.mode} {s.limit} · {s.language}"
        extras = [n for n, on in (("punctuation", s.punctuation), ("numbers", s.numbers)) if on]
        if s.adaptive != "normal":
            extras.append(f"adaptive {s.adaptive}")
        kind = " · ".join([kind] + extras)
        rows = [
            [("type   ", "dim"), (kind, "text")],
            [("time   ", "dim"), (f"{res.duration:.1f} s" if res.duration < 10 else f"{res.duration:.0f} s", "text")],
            [("chars  ", "dim"), (str(res.correct_chars), "text"), (" ok  ", "dim"),
             (str(res.incorrect_chars), "text"), (" wrong  ", "dim"),
             (str(res.extra_chars), "text"), (" extra  ", "dim"),
             (str(res.missed_chars), "text"), (" missed", "dim")],
        ]
        for i, row in enumerate(rows):
            c.segs(y + 1 + i, x + 3, fit(row, w - 6))

    def draw_mistyped(self, y: int, x: int, w: int, summary: Summary) -> None:
        c = self.canvas
        words = summary.mistyped
        c.box(y, x, 5, w, "words with errors", [(str(len(words)), "dim")] if words else ())
        if not words:
            c.put(y + 1, x + 3, "no mistakes: a clean run", "dim")
            return
        lines: List[List[Seg]] = [[], []]
        li = 0
        for word, weight in words:
            part = [(word, "err"), (f" ×{weight:.1f}", "dim")]
            gap = [("   ", "text")] if lines[li] else []
            if seg_len(lines[li]) + seg_len(gap) + seg_len(part) > w - 6:
                li += 1
                if li >= len(lines):
                    break
                gap = []
            lines[li] += gap + part
        for i, line in enumerate(lines):
            c.segs(y + 1 + i, x + 3, fit(line, w - 6))
        note = "weights for upcoming tests" if self.session.settings.adaptive != "off" else "adaptive is off"
        c.put(y + 3, x + 3, note, "dim")

    # ------------------------------------------------------------ stats
    def draw_stats(self, x0: int, cw: int, h: int) -> None:
        session = self.session
        lang = session.language
        store = session.store
        history = store.history(lang)
        ov = overview(history)
        self.draw_header(0, x0, cw, [("statistics", "dim"), SEP, (lang, "text")])
        weak_keys = store.weak_keys(lang, 3)
        status = [(f"adaptive {session.settings.adaptive}", "dim"), SEP,
                  (plural(store.weak_word_count(lang), "weak word"), "dim")]
        if weak_keys:
            status += [SEP, ("weak keys ", "dim"), (" ".join(k for k, _ in weak_keys), "warn")]
        self.draw_footer(h, x0, cw, [("tab", "new test"), ("← →", "language"), ("esc", "back")], status)

        room = h - 4
        bottom_h = 8 if room >= 4 + 1 + 6 + 1 + 8 + 1 else (6 if room >= 4 + 1 + 5 + 1 + 6 else 0)
        chart_rows = max(2, min(5, room - 4 - 1 - 3 - (bottom_h + 1 if bottom_h else 0) - 1))
        chart_h = chart_rows + 3
        show_chart = room >= 4 + 1 + chart_h
        items: List[Optional[int]] = [None, 4]
        if show_chart:
            items += [1, chart_h]
        if bottom_h:
            items += [1, bottom_h]
        items.append(None)
        ys = stack(1, h - 3, items)

        if ov.tests:
            best = ov.best
            tiles = [
                ("tests", str(ov.tests), f"{fmt_duration(ov.seconds)} typed", []),
                ("best", f"{best['wpm']:.0f}", f"wpm · {best['mode']} {best['limit']}", []),
                ("last 10", f"{ov.last_avg:.0f}",
                 f"wpm · {ov.last_avg - ov.first_avg:+.0f} vs first" if ov.first_avg is not None else "wpm", []),
                ("accuracy", f"{ov.last_acc:.1f}%",
                 f"{ov.last_acc - ov.first_acc:+.1f} vs first" if ov.first_acc is not None else "last 10 tests", []),
            ]
        else:
            tiles = [("tests", "0", "no tests yet", []), ("best", "–", "wpm", []),
                     ("last 10", "–", "wpm", []), ("accuracy", "–", "last 10 tests", [])]
        self.draw_tiles(ys[1], x0, cw, tiles)

        if show_chart:
            count = min(len(ov.wpms), max(2, (cw - 11) // 2))
            count = min(count, 40)
            wpms = ov.wpms[-count:]
            avg = moving_average(ov.wpms)[-count:]
            first = ov.tests - len(wpms) + 1
            legend = [("⣀⡠", "text"), (" 5-test avg  ", "dim"), ("⣀⡠", "gray"), (" each test", "dim")]
            self.draw_chart(ys[3], x0, cw, chart_rows, f"progress · last {len(wpms)} tests" if len(wpms) > 1 else "progress",
                            legend, [wpms, avg], [f"#{first + i}" for i in range(len(wpms))],
                            empty="finish two tests to see your progress")

        if bottom_h:
            y = ys[-2]
            keys_w = 53  # room for a full keyboard row of " й " cells
            ww = cw - 2 - keys_w if cw - 2 - keys_w >= 36 else (cw - 2) // 2
            self.draw_weak_words(y, x0, ww, bottom_h)
            self.draw_heatmap(y, x0 + ww + 2, cw - ww - 2, bottom_h, weak_keys)

    def draw_weak_words(self, y: int, x: int, w: int, h: int) -> None:
        c, session = self.canvas, self.session
        lang = session.language
        weak = session.store.weak_words(lang, h - 2)
        c.box(y, x, h, w, "words that trip you up",
              [(str(session.store.weak_word_count(lang)), "dim")] if weak else ())
        if not weak:
            c.put(y + 1, x + 3, "nothing yet: keep typing", "dim")
            return
        weights = sorted(((word, e, session.model.weight(word)) for word, e in weak), key=lambda x: -x[2])
        top = max(wt for _, _, wt in weights)
        name_w = min(12, max(len(word) for word, _, _ in weights))
        bar_n = max(3, min(12, w - 6 - name_w - 1 - 2 - 6 - 4))
        for i, (word, e, weight) in enumerate(weights):
            filled = max(1, round(weight / top * bar_n))
            row = [(f"{word[:name_w]:<{name_w}} ", "text"), ("▕", "line"), ("▌" * filled, "text"),
                   ("▌" * (bar_n - filled), "off"), ("▏", "line"),
                   (f" {e['e']}/{e['n']:<4} ", "dim"), (f"×{weight:.1f}", "dim")]
            c.segs(y + 1 + i, x + 3, fit(row, w - 6))

    def draw_heatmap(self, y: int, x: int, w: int, h: int, weak_keys) -> None:
        c, session = self.canvas, self.session
        rates = session.store.char_miss_rates(session.language)
        right = [(" ".join(f"{k} {r * 100:.0f}%" for k, r in weak_keys), "err")] if weak_keys else ()
        c.box(y, x, h, w, "missed keys", right)
        base = statistics.mean(rates.values()) if rates else 0.0
        rows = session.layout
        inner = w - 6
        cell = 3 if len(rows[0]) * 4 - 1 <= inner else 1  # " й " cells, or bare letters
        gap = 1
        for r, keys in enumerate(rows):
            xx = x + 3 + r * (2 if cell == 3 else 1)
            for ch in keys:
                style = heat_style(rates[ch], base) if ch in rates else "faint"
                xx = c.put(y + 1 + r, xx, f" {ch} " if cell == 3 else ch, style) + gap
        if h >= 7:
            legend = [("fewer ", "dim"), ("  ", "heat0"), ("  ", "heat1"), ("  ", "warn_chip"),
                      ("  ", "err_chip"), (" more   ", "dim"), ("·", "faint"), (" no data", "dim")]
            c.segs(y + h - 2, x + 3, fit(legend, w - 6))

    # ------------------------------------------------------------- menu
    def draw_menu(self, h: int, w: int) -> None:
        c = self.canvas
        items = self.visible_items()
        all_items = self.menu_items()
        mw = min(50, w - 4)
        mh = 3 + 3 + len(all_items) + 1 + 1
        mh = min(mh, h)
        mx, my = (w - mw) // 2, max(0, (h - mh) // 2)
        c.box(my, mx, mh, mw, "settings", [("esc", "dim")], clear=True)
        # filter field
        fx, fw = mx + 2, mw - 4
        c.box(my + 1, fx, 3, fw)
        prompt_x = c.put(my + 2, fx + 2, "› ", "dim")
        text = self.menu_filter
        c.put(my + 2, prompt_x, text, "text")
        c.cursor = (my + 2, prompt_x + len(text))
        if not text:
            c.put(my + 2, prompt_x + 2, "type to filter", "dim")
        self.menu_sel = min(self.menu_sel, max(0, len(items) - 1))
        ry = my + 4
        for i, (item, label, value) in enumerate(items):
            if ry >= my + mh - 3:
                break
            selected = i == self.menu_sel
            cyclable = item in ("mode", "count", "language", "punctuation", "numbers", "adaptive")
            if selected and cyclable:
                value = f"‹ {value} ›"
            if item == "reset" and selected and self.confirm_reset:
                value = "enter again to reset"
            style = "sel" if selected else "text"
            c.put(ry, mx + 1, " " * (mw - 2), style)
            c.put(ry, mx + 3, ("› " if selected else "  ") + label, style)
            vstyle = "sel" if selected else "dim"
            if item == "reset" and selected and self.confirm_reset:
                vstyle = "err"
            c.put(ry, mx + mw - 3 - len(value), value, vstyle)
            ry += 1
        if not items:
            c.put(ry, mx + 5, "nothing matches", "dim")
        hints: List[Seg] = key_hint("↑↓", "move") + [("  ", "dim")] + key_hint("←→", "change") + \
            [("  ", "dim")] + key_hint("enter", "pick")
        c.segs(my + mh - 2, mx + 3, fit(hints, mw - 6))


def heat_style(rate: float, base: float) -> str:
    if rate >= max(0.1, base * 2.5):
        return "err_chip"
    if rate >= max(0.05, base * 1.6):
        return "warn_chip"
    if rate > base and rate >= 0.02:
        return "heat1"
    return "heat0"


def latin_map() -> Dict[str, str]:
    """Cyrillic letter -> the latin letter on the same key (ЙЦУКЕН vs QWERTY)."""
    out = {}
    for cyr, lat in zip(LAYOUTS["cyrillic"], LAYOUTS["latin"]):
        for a, b in zip(cyr, lat):
            out[a] = b
    out["ы"] = "s"
    return out


def run(session: Session) -> None:
    locale.setlocale(locale.LC_ALL, "")
    app = App(session)
    curses.wrapper(app.run)
