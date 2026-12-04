"""Command line entry point."""

from __future__ import annotations

import argparse
import sys
from typing import List, Optional

from . import __version__
from .config import ADAPTIVE, MODES, Settings, config_path, stats_path
from .session import Session, overview
from .stats import StatsStore
from .wordlists import LANGUAGES


def parse_args(argv: Optional[List[str]]) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        prog="drukar",
        description="Terminal typing trainer that brings back the words you mistype.",
        epilog="Flags change the saved settings, the same way the in-app menu does.",
    )
    p.add_argument("-l", "--language", choices=sorted(LANGUAGES))
    p.add_argument("-m", "--mode", choices=MODES)
    p.add_argument("-n", "--count", type=int, metavar="N",
                   help="words per test (words, mistakes) or seconds (time mode)")
    p.add_argument("-a", "--adaptive", choices=ADAPTIVE,
                   help="off: uniform words; normal: weak words come more often; focus: mostly weak words")
    p.add_argument("--punctuation", action=argparse.BooleanOptionalAction)
    p.add_argument("--numbers", action=argparse.BooleanOptionalAction)
    p.add_argument("--stats", action="store_true", help="print statistics and exit")
    p.add_argument("--version", action="version", version=f"drukar {__version__}")
    return p.parse_args(argv)


def apply_args(settings: Settings, args: argparse.Namespace) -> bool:
    changed = False
    for name in ("language", "mode", "adaptive", "punctuation", "numbers"):
        value = getattr(args, name)
        if value is not None:
            setattr(settings, name, value)
            changed = True
    if args.count is not None:
        if args.count < 1:
            raise SystemExit("drukar: --count must be at least 1")
        if settings.mode == "time":
            settings.time_limit = args.count
        else:
            settings.word_count = args.count
        changed = True
    return changed


def print_stats(store: StatsStore, language: str) -> None:
    ov = overview(store.history(language))
    print(f"{language}: {ov.tests} tests")
    if ov.tests:
        best = ov.best
        print(f"  best      {best['wpm']:.0f} wpm ({best['mode']} {best['limit']})")
        print(f"  last 10   {ov.last_avg:.0f} wpm, {ov.last_acc:.1f}% accuracy")
    weak = store.weak_words(language, 10)
    if weak:
        print("  weak words  " + ", ".join(w for w, _ in weak))
    keys = store.weak_keys(language, 5)
    if keys:
        print("  weak keys   " + "  ".join(f"{k} {r * 100:.0f}%" for k, r in keys))


def main(argv: Optional[List[str]] = None) -> int:
    args = parse_args(argv)
    cfg = config_path()
    settings = Settings.load(cfg)
    changed = apply_args(settings, args)
    store = StatsStore(stats_path())
    session = Session(settings, store, config_file=cfg)
    if changed:
        session.save_settings()
    if args.stats:
        print_stats(store, session.language)
        return 0
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        print("drukar: needs an interactive terminal (try --stats)", file=sys.stderr)
        return 1
    from .ui import run

    run(session)
    return 0
