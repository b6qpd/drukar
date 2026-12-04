"""Glue between settings, statistics and typing tests, kept free of curses."""

from __future__ import annotations

import random
import statistics
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from .config import ADAPTIVE, COUNTS, MODES, Settings
from .engine import Results, TypingTest
from .generator import WordGenerator
from .stats import WEAK_THRESHOLD, StatsStore, WeightModel
from .wordlists import LANGUAGES, layout_for


@dataclass
class Summary:
    """What the results screen needs after a finished test."""

    results: Results
    mistakes: int
    best_before: Optional[float]
    is_best: bool
    recent_avg: Optional[float]  # average wpm of up to 10 earlier tests
    mistyped: List[Tuple[str, float]]  # (word, its weight for the next tests)
    test_number: int
    recorded: bool


@dataclass
class Overview:
    """Aggregates for the statistics screen."""

    tests: int = 0
    seconds: float = 0.0
    best: Optional[dict] = None
    last_avg: Optional[float] = None
    first_avg: Optional[float] = None
    last_acc: Optional[float] = None
    first_acc: Optional[float] = None
    wpms: List[float] = field(default_factory=list)


def moving_average(values: Sequence[float], window: int = 5) -> List[float]:
    out = []
    for i in range(len(values)):
        part = values[max(0, i - window + 1): i + 1]
        out.append(sum(part) / len(part))
    return out


def overview(history: List[dict]) -> Overview:
    ov = Overview(tests=len(history))
    if not history:
        return ov
    ov.seconds = sum(h.get("dur", 0.0) for h in history)
    ov.best = max(history, key=lambda h: h["wpm"])
    ov.wpms = [h["wpm"] for h in history]
    last, first = history[-10:], history[:10]
    ov.last_avg = statistics.mean(h["wpm"] for h in last)
    ov.last_acc = statistics.mean(h["acc"] for h in last)
    if len(history) > 10:
        ov.first_avg = statistics.mean(h["wpm"] for h in first)
        ov.first_acc = statistics.mean(h["acc"] for h in first)
    return ov


class Session:
    def __init__(
        self,
        settings: Settings,
        store: StatsStore,
        config_file: Optional[str] = None,
        rng: Optional[random.Random] = None,
        languages: Optional[Dict[str, Sequence[str]]] = None,
    ):
        self.settings = settings
        self.store = store
        self.config_file = config_file
        self.rng = rng or random.Random()
        self.languages = languages or LANGUAGES
        if settings.language not in self.languages:
            settings.language = next(iter(self.languages))
        self.model: WeightModel = store.weight_model(self.language)
        self.test: TypingTest = self._make_test()
        self._closed = False

    # ---------------------------------------------------------- settings
    @property
    def language(self) -> str:
        return self.settings.language

    @property
    def pool(self) -> Sequence[str]:
        return self.languages[self.language]

    @property
    def layout(self) -> List[str]:
        return layout_for(self.pool)

    def change(self, name: str, step: int = 1) -> None:
        """Cycle one setting forward or back and start a fresh test."""
        s = self.settings
        if name == "mode":
            s.mode = _cycle(MODES, s.mode, step)
        elif name == "count":
            if s.mode == "time":
                s.time_limit = _cycle(COUNTS["time"], s.time_limit, step)
            else:
                s.word_count = _cycle(COUNTS["words"], s.word_count, step)
        elif name == "language":
            s.language = _cycle(list(self.languages), s.language, step)
        elif name == "adaptive":
            s.adaptive = _cycle(ADAPTIVE, s.adaptive, step)
        elif name in ("punctuation", "numbers"):
            setattr(s, name, not getattr(s, name))
        else:
            raise ValueError(f"unknown setting: {name}")
        self.save_settings()
        self.model = self.store.weight_model(self.language)
        self.new_test()

    def save_settings(self) -> None:
        if self.config_file:
            try:
                self.settings.save(self.config_file, self.language)
            except OSError:
                pass

    # ------------------------------------------------------------- tests
    def mistake_words(self) -> List[Tuple[str, float]]:
        """Words with a high error score, with their weights, worst first."""
        words = self.store.data["languages"].get(self.language, {}).get("words", {})
        out = [(w, self.model.weight(w)) for w, e in words.items() if e["s"] >= WEAK_THRESHOLD]
        out.sort(key=lambda x: -x[1])
        return out

    @property
    def mistakes_fallback(self) -> bool:
        """Mistakes mode with nothing to practise yet: regular words are used."""
        return self.settings.mode == "mistakes" and not self.mistake_words()

    def _generator(self) -> WordGenerator:
        s = self.settings
        if s.mode == "mistakes":
            weak = self.mistake_words()
            if weak:
                # numbers would replace the very words to practise, so leave them out
                return WordGenerator(
                    [w for w, _ in weak],
                    punctuation=s.punctuation,
                    rng=self.rng,
                    weights=[wt for _, wt in weak],
                )
        return WordGenerator(
            self.pool,
            self.model,
            adaptive=s.adaptive,
            punctuation=s.punctuation,
            numbers=s.numbers,
            rng=self.rng,
        )

    def _make_test(self, words: Optional[List[str]] = None) -> TypingTest:
        s = self.settings
        gen = self._generator()
        if words is None:
            first = 60 if s.mode == "time" else s.word_count
            words = gen.take(first)
        mode = "time" if s.mode == "time" else "words"
        return TypingTest(words, mode=mode, limit=s.limit, more=gen.take if s.mode == "time" else None)

    def abandon(self) -> None:
        """An unfinished test still teaches the word and key statistics."""
        if not self._closed and self.test.started and not self.test.finished:
            self._record_attempts()
            self.model = self.store.weight_model(self.language)
            self._save_store()
        self._closed = True

    def new_test(self, repeat: bool = False) -> None:
        self.abandon()
        words = None
        if repeat:
            words = [w.target for w in self.test.words]
            if self.settings.mode != "time":
                words = words[: self.settings.word_count]
        self.test = self._make_test(words)
        self._closed = False

    def _record_attempts(self) -> None:
        self.store.record_words(self.language, self.test.word_records())
        self.store.record_chars(self.language, self.test.char_records())

    def _save_store(self) -> None:
        try:
            self.store.save()
        except OSError:
            pass

    def finish(self) -> Summary:
        """Store the finished test and describe it for the results screen."""
        test, s = self.test, self.settings
        res = test.results()
        mistakes = sum(1 for k in test.keystrokes if not k.ok)
        history = self.store.history(self.language)
        best_before = self.store.best_wpm(self.language, s.mode, s.limit)
        recent = history[-10:]
        recent_avg = statistics.mean(h["wpm"] for h in recent) if recent else None
        valid = test.finished and any(k.ok for k in test.keystrokes)
        plain = not s.punctuation and not s.numbers
        recorded = False
        if not self._closed:
            self._record_attempts()
            if valid:
                self.store.record_result({
                    "lang": self.language,
                    "mode": s.mode,
                    "limit": s.limit,
                    "wpm": round(res.wpm, 2),
                    "raw": round(res.raw, 2),
                    "acc": round(res.accuracy, 2),
                    "cons": round(res.consistency, 2),
                    "dur": round(res.duration, 2),
                    "punctuation": s.punctuation,
                    "numbers": s.numbers,
                    "adaptive": s.adaptive,
                })
                recorded = True
            self._save_store()
            self.model = self.store.weight_model(self.language)
            self._closed = True
        mistyped = []
        for word in res.mistyped_words:
            mistyped.append((word, self.model.weight(word)))
        return Summary(
            results=res,
            mistakes=mistakes,
            best_before=best_before,
            is_best=recorded and plain and best_before is not None and res.wpm > best_before,
            recent_avg=recent_avg,
            mistyped=mistyped,
            test_number=len(self.store.history(self.language)),
            recorded=recorded,
        )

    def reset_stats(self) -> None:
        self.store.reset(self.language)
        self._save_store()
        self.model = self.store.weight_model(self.language)
        self._closed = True
        self.new_test()

    # ----------------------------------------------------------- queries
    def weight(self, word: str) -> float:
        if self.settings.adaptive == "off":
            return 1.0
        return self.model.weight(word)


def _cycle(options: Sequence, current, step: int):
    options = list(options)
    try:
        i = options.index(current)
    except ValueError:
        return options[0]
    return options[(i + step) % len(options)]
