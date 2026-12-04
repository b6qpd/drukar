"""Weighted word generator: words you struggle with are drawn more often."""

from __future__ import annotations

import random
from typing import List, Optional, Sequence

from .stats import WeightModel

FOCUS_MIN_WEIGHT = 2.5  # words at or above this weight count as "weak" in focus mode
FOCUS_SHARE = 0.7  # share of focus-mode words drawn from the weak set


class WordGenerator:
    def __init__(
        self,
        pool: Sequence[str],
        model: Optional[WeightModel] = None,
        adaptive: str = "normal",
        punctuation: bool = False,
        numbers: bool = False,
        rng: Optional[random.Random] = None,
        weights: Optional[Sequence[float]] = None,
    ):
        if weights is not None:
            pairs = dict(p for p in zip(pool, weights) if p[0])
            self.pool, weights = list(pairs), list(pairs.values())
        else:
            self.pool = list(dict.fromkeys(w for w in pool if w))
        if not self.pool:
            raise ValueError("the word list is empty")
        self.rng = rng or random.Random()
        self.punctuation = punctuation
        self.numbers = numbers
        if weights is not None:
            self.weights = list(weights)
        elif model is None or adaptive == "off":
            self.weights = [1.0] * len(self.pool)
        else:
            self.weights = [model.weight(w) for w in self.pool]
        self.focus: List[str] = []
        self.focus_weights: List[float] = []
        if adaptive == "focus":
            for w, wt in zip(self.pool, self.weights):
                if wt >= FOCUS_MIN_WEIGHT:
                    self.focus.append(w)
                    self.focus_weights.append(wt)
        self._last: Optional[str] = None
        self._capitalize = True

    def _pick(self) -> str:
        word = self.pool[0]
        for _ in range(6):
            if len(self.focus) >= 3 and self.rng.random() < FOCUS_SHARE:
                word = self.rng.choices(self.focus, self.focus_weights)[0]
            else:
                word = self.rng.choices(self.pool, self.weights)[0]
            if word != self._last or len(self.pool) < 2:
                break
        else:
            word = self.rng.choice([w for w in self.pool if w != self._last])
        self._last = word
        return word

    def _decorate(self, word: str) -> str:
        rng = self.rng
        if self.numbers and rng.random() < 0.1:
            word = str(rng.randint(0, 10 ** rng.randint(1, 4) - 1))
        if self.punctuation:
            if self._capitalize:
                word = word[:1].upper() + word[1:]
                self._capitalize = False
            r = rng.random()
            if r < 0.10:
                word += ","
            elif r < 0.17:
                word += "."
                self._capitalize = True
            elif r < 0.19:
                word += "?"
                self._capitalize = True
            elif r < 0.20:
                word += "!"
                self._capitalize = True
            elif r < 0.22:
                word += ":"
            elif r < 0.24:
                word = f'"{word}"'
        return word

    def take(self, n: int) -> List[str]:
        return [self._decorate(self._pick()) for _ in range(n)]
