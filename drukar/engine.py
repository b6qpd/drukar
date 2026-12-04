"""Core typing-test logic, independent of the terminal UI."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Callable, List, Optional

# Characters that are treated as the same key press (Ukrainian layouts emit
# different apostrophes depending on the system).
EQUIVALENT_CHARS = {"’": "'", "ʼ": "'", "‘": "'"}
MAX_EXTRA_CHARS = 10
BUFFER_AHEAD = 40


def canonical(ch: str) -> str:
    return EQUIVALENT_CHARS.get(ch, ch)


@dataclass
class Word:
    target: str
    typed: str = ""
    had_error: bool = False  # any wrong key press, even if corrected later
    submitted: bool = False
    revisited: bool = False
    end_time: Optional[float] = None

    @property
    def correct(self) -> bool:
        return self.typed == self.target


@dataclass
class Keystroke:
    time: float
    ok: bool
    expected: Optional[str]  # None for extra characters past the word end
    counts: bool = True  # False for follow-up errors after the first slip


@dataclass
class SecondSample:
    wpm: float
    raw: float
    errors: int


@dataclass
class WordRecord:
    word: str
    had_error: bool
    cpm: Optional[float]


@dataclass
class Results:
    wpm: float
    raw: float
    accuracy: float
    consistency: float
    duration: float
    correct_chars: int
    incorrect_chars: int
    extra_chars: int
    missed_chars: int
    samples: List[SecondSample]
    mistyped_words: List[str]


def kogasa(cv: float) -> float:
    """Map a coefficient of variation to a 0..100 consistency score."""
    return 100 * (1 - math.tanh(cv + cv**3 / 3 + cv**5 / 5))


class TypingTest:
    """State of one test: the words, what was typed and when."""

    def __init__(
        self,
        words: List[str],
        mode: str = "words",
        limit: int = 25,
        more: Optional[Callable[[int], List[str]]] = None,
    ):
        if not words:
            raise ValueError("a test needs at least one word")
        self.words = [Word(w) for w in words]
        self.mode = mode
        self.limit = limit
        self.more = more
        self.idx = 0
        self.start_time: Optional[float] = None
        self.end_time: Optional[float] = None
        self.keystrokes: List[Keystroke] = []
        self._ensure_buffer()

    # ----------------------------------------------------------- state
    @property
    def started(self) -> bool:
        return self.start_time is not None

    @property
    def finished(self) -> bool:
        return self.end_time is not None

    @property
    def current(self) -> Word:
        return self.words[self.idx]

    def elapsed(self, now: float) -> float:
        if self.start_time is None:
            return 0.0
        end = self.end_time if self.end_time is not None else now
        return end - self.start_time

    def progress_label(self, now: float) -> str:
        if self.mode == "time":
            return str(max(0, math.ceil(self.limit - self.elapsed(now))))
        done = sum(1 for w in self.words if w.submitted)
        return f"{done}/{len(self.words)}"

    def _ensure_buffer(self) -> None:
        if self.mode == "time" and self.more is not None:
            missing = BUFFER_AHEAD - (len(self.words) - self.idx)
            if missing > 0:
                self.words.extend(Word(w) for w in self.more(missing + 20))

    # ----------------------------------------------------------- input
    def type_char(self, ch: str, now: float) -> None:
        if self.finished:
            return
        if self.start_time is None:
            self.start_time = now
        word = self.current
        ch = canonical(ch)
        pos = len(word.typed)
        if pos >= len(word.target) + MAX_EXTRA_CHARS:
            return
        expected = word.target[pos] if pos < len(word.target) else None
        ok = expected == ch
        # Only the first slip in a word blames the expected key; the keys after
        # it are usually wrong just because the input is out of step.
        counts = ok or word.typed == word.target[:pos]
        if not ok:
            word.had_error = True
        self.keystrokes.append(Keystroke(now, ok, expected, counts))
        word.typed += ch
        if self.mode == "words" and self.idx == len(self.words) - 1 and word.correct:
            self._submit(word, now)
            self.end_time = now

    def space(self, now: float) -> None:
        if self.finished or not self.started:
            return
        word = self.current
        if not word.typed:
            return
        ok = word.correct
        if not ok:
            word.had_error = True
        self.keystrokes.append(Keystroke(now, ok, " "))
        self._submit(word, now)
        if self.idx == len(self.words) - 1:
            self.end_time = now
            return
        self.idx += 1
        self._ensure_buffer()

    def backspace(self, now: float) -> None:
        if self.finished:
            return
        word = self.current
        if word.typed:
            word.typed = word.typed[:-1]
        else:
            self._go_back()

    def delete_word(self, now: float) -> None:
        if self.finished:
            return
        word = self.current
        if word.typed:
            word.typed = ""
        elif self._go_back():
            self.current.typed = ""

    def tick(self, now: float) -> None:
        if (
            self.mode == "time"
            and self.started
            and not self.finished
            and now - self.start_time >= self.limit
        ):
            self.end_time = self.start_time + self.limit

    def _submit(self, word: Word, now: float) -> None:
        word.submitted = True
        word.end_time = now

    def _go_back(self) -> bool:
        """Step back into the previous word, allowed only if it has mistakes."""
        if self.idx == 0:
            return False
        prev = self.words[self.idx - 1]
        if prev.correct:
            return False
        self.idx -= 1
        prev.submitted = False
        prev.end_time = None
        prev.revisited = True
        return True

    # --------------------------------------------------------- results
    def results(self) -> Results:
        start = self.start_time or 0.0
        if self.end_time is not None:
            end = self.end_time
        elif self.keystrokes:
            end = self.keystrokes[-1].time
        else:
            end = start
        duration = max(end - start, 0.001)
        minutes = duration / 60

        words = self.words[: self.idx + 1]
        correct = incorrect = extra = missed = 0
        for w in words:
            for a, b in zip(w.typed, w.target):
                if a == b:
                    correct += 1
                else:
                    incorrect += 1
            extra += max(0, len(w.typed) - len(w.target))
            if w.submitted:
                missed += max(0, len(w.target) - len(w.typed))

        before = words[:-1]
        current = words[-1]
        correct_word_chars = sum(len(w.target) + 1 for w in before if w.correct)
        if current.correct:
            correct_word_chars += len(current.target)
        elif self.mode == "time" and current.target.startswith(current.typed):
            correct_word_chars += len(current.typed)
        raw_chars = sum(len(w.typed) for w in words) + len(before)

        total_keys = len(self.keystrokes)
        ok_keys = sum(1 for k in self.keystrokes if k.ok)
        accuracy = 100 * ok_keys / total_keys if total_keys else 0.0

        samples = self._samples(start, duration)
        raws = [s.raw for s in samples]
        if len(raws) > 1 and raws[0] > 0:
            mean = sum(raws) / len(raws)
            std = math.sqrt(sum((r - mean) ** 2 for r in raws) / len(raws))
            consistency = max(0.0, min(100.0, kogasa(std / mean))) if mean else 0.0
        else:
            consistency = 100.0 if raws and raws[0] > 0 else 0.0

        mistyped = []
        for w in words:
            if w.had_error and (w.typed or w.submitted) and w.target not in mistyped:
                mistyped.append(w.target)

        return Results(
            wpm=correct_word_chars / 5 / minutes,
            raw=raw_chars / 5 / minutes,
            accuracy=accuracy,
            consistency=consistency,
            duration=duration,
            correct_chars=correct,
            incorrect_chars=incorrect,
            extra_chars=extra,
            missed_chars=missed,
            samples=samples,
            mistyped_words=mistyped,
        )

    def _samples(self, start: float, duration: float) -> List[SecondSample]:
        n = max(1, math.ceil(duration - 1e-9))
        counts = [0] * n
        errors = [0] * n
        oks = [0] * n
        for k in self.keystrokes:
            i = min(max(int(k.time - start), 0), n - 1)
            counts[i] += 1
            if k.ok:
                oks[i] += 1
            else:
                errors[i] += 1
        samples = []
        cum_ok = 0
        for i in range(n):
            length = min(1.0, duration - i) or 1.0
            cum_ok += oks[i]
            elapsed_min = (i + length) / 60
            samples.append(
                SecondSample(
                    wpm=cum_ok / 5 / elapsed_min,
                    raw=counts[i] / 5 * 60 / length,
                    errors=errors[i],
                )
            )
        return samples

    def word_records(self) -> List[WordRecord]:
        """Per-word outcome used to update adaptive statistics."""
        records = []
        for i, w in enumerate(self.words[: self.idx + 1]):
            if not (w.submitted or (w.typed and w.had_error)):
                continue
            cpm = None
            if w.submitted and w.correct and not w.revisited and w.end_time is not None:
                if i == 0:
                    begin, chars = self.start_time, len(w.target)
                else:
                    prev = self.words[i - 1]
                    begin = None if prev.revisited else prev.end_time
                    chars = len(w.target) + 1
                if begin is not None and w.end_time - begin > 0.05:
                    cpm = chars / (w.end_time - begin) * 60
            records.append(WordRecord(w.target, w.had_error, cpm))
        return records

    def char_records(self):
        """(expected char, ok, counts) for every key press aimed at a letter."""
        return [
            (k.expected, k.ok, k.counts)
            for k in self.keystrokes
            if k.expected is not None and k.expected != " "
        ]
