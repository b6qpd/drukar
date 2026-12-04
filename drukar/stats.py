"""Persistent per-word and per-key statistics that drive adaptive word selection."""

from __future__ import annotations

import json
import os
import statistics
import time
from typing import Dict, List, Optional, Tuple

from .engine import canonical

WORD_ALPHA = 0.35  # how fast a word's error score follows new attempts
SPEED_ALPHA = 0.3
CHAR_WINDOW = 400  # key counters are halved past this, so recent typing dominates
WEAK_THRESHOLD = 0.15
MIN_CHAR_SAMPLES = 8
HISTORY_LIMIT = 2000
PUNCTUATION = ".,!?;:\"'()-«»—"

ERROR_WEIGHT = 12.0  # a word typed wrong once gets ~5x the base weight
SLOW_WEIGHT_MAX = 3.0
KEY_WEIGHT_MAX = 4.0


def word_key(word: str) -> Optional[str]:
    """Normalise a displayed word (with punctuation or capitals) to a stats key."""
    key = "".join(canonical(c) for c in word).strip(PUNCTUATION).lower()
    return key if any(c.isalpha() for c in key) else None


class WeightModel:
    """Turns stored statistics into a sampling weight for each word."""

    def __init__(self, words: Dict[str, dict], char_rates: Dict[str, float]):
        self.words = words
        self.char_rates = char_rates
        cpms = [e["c"] for e in words.values() if e.get("c")]
        self.avg_cpm = statistics.median(cpms) if len(cpms) >= 10 else None
        self.base_rate = statistics.mean(char_rates.values()) if char_rates else 0.0

    def weight(self, word: str) -> float:
        key = word_key(word) or word.lower()
        weight = 1.0
        entry = self.words.get(key)
        if entry:
            weight += ERROR_WEIGHT * entry["s"]
            if self.avg_cpm and entry.get("c"):
                ratio = self.avg_cpm / entry["c"]
                if ratio > 1.15:
                    weight += min(SLOW_WEIGHT_MAX, (ratio - 1) * 4)
        if self.char_rates:
            worst = max((self.char_rates.get(c, 0.0) for c in key), default=0.0)
            excess = worst - self.base_rate
            if excess > 0:
                weight += min(KEY_WEIGHT_MAX, excess * 40)
        return weight


class StatsStore:
    def __init__(self, path: str):
        self.path = path
        self.data = self._load()

    def _load(self) -> dict:
        try:
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict) and data.get("version") == 1:
                data.setdefault("languages", {})
                data.setdefault("history", [])
                return data
        except (OSError, ValueError):
            pass
        return {"version": 1, "languages": {}, "history": []}

    def save(self) -> None:
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.data, f, ensure_ascii=False, separators=(",", ":"))
        os.replace(tmp, self.path)

    def _lang(self, lang: str) -> dict:
        return self.data["languages"].setdefault(lang, {"words": {}, "chars": {}})

    # --------------------------------------------------------- recording
    def record_words(self, lang: str, records) -> None:
        words = self._lang(lang)["words"]
        for r in records:
            key = word_key(r.word)
            if not key:
                continue
            e = words.setdefault(key, {"n": 0, "e": 0, "s": 0.0, "c": None})
            e["n"] += 1
            if r.had_error:
                e["e"] += 1
            e["s"] = round(e["s"] * (1 - WORD_ALPHA) + WORD_ALPHA * (1.0 if r.had_error else 0.0), 4)
            if r.cpm:
                e["c"] = round(r.cpm if not e.get("c") else e["c"] * (1 - SPEED_ALPHA) + SPEED_ALPHA * r.cpm, 1)

    def record_chars(self, lang: str, records) -> None:
        chars = self._lang(lang)["chars"]
        for ch, ok, counts in records:
            ch = ch.lower()
            if not ch.strip() or not (ok or counts):
                continue
            e = chars.setdefault(ch, {"h": 0, "m": 0})
            e["h" if ok else "m"] += 1
            if e["h"] + e["m"] > CHAR_WINDOW:
                e["h"] = round(e["h"] / 2, 2)
                e["m"] = round(e["m"] / 2, 2)

    def record_result(self, entry: dict) -> None:
        entry.setdefault("ts", int(time.time()))
        self.data["history"].append(entry)
        del self.data["history"][:-HISTORY_LIMIT]

    def reset(self, lang: str) -> None:
        self.data["languages"].pop(lang, None)
        self.data["history"] = [h for h in self.data["history"] if h.get("lang") != lang]

    # ----------------------------------------------------------- queries
    def history(self, lang: Optional[str] = None) -> List[dict]:
        return [h for h in self.data["history"] if lang is None or h.get("lang") == lang]

    def best_wpm(self, lang: str, mode: str, limit: int) -> Optional[float]:
        values = [
            h["wpm"]
            for h in self.history(lang)
            if h.get("mode") == mode and h.get("limit") == limit
            and not h.get("punctuation") and not h.get("numbers")
        ]
        return max(values) if values else None

    def char_miss_rates(self, lang: str) -> Dict[str, float]:
        chars = self._lang(lang)["chars"] if lang in self.data["languages"] else {}
        rates = {}
        for ch, e in chars.items():
            total = e["h"] + e["m"]
            if total >= MIN_CHAR_SAMPLES:
                rates[ch] = e["m"] / total
        return rates

    def weak_keys(self, lang: str, limit: int = 3) -> List[Tuple[str, float]]:
        rates = self.char_miss_rates(lang)
        if not rates:
            return []
        base = statistics.mean(rates.values())
        weak = [(c, r) for c, r in rates.items() if r > base + 0.01 and r >= 0.02]
        weak.sort(key=lambda x: -x[1])
        return weak[:limit]

    def weak_words(self, lang: str, limit: int = 10) -> List[Tuple[str, dict]]:
        words = self.data["languages"].get(lang, {}).get("words", {})
        weak = [(w, e) for w, e in words.items() if e["s"] >= WEAK_THRESHOLD]
        weak.sort(key=lambda x: (-x[1]["s"], -x[1]["e"]))
        return weak[:limit]

    def weak_word_count(self, lang: str) -> int:
        words = self.data["languages"].get(lang, {}).get("words", {})
        return sum(1 for e in words.values() if e["s"] >= WEAK_THRESHOLD)

    def weight_model(self, lang: str) -> WeightModel:
        words = self.data["languages"].get(lang, {}).get("words", {})
        return WeightModel(words, self.char_miss_rates(lang))
