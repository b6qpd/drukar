"""User settings and file locations."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, fields

MODES = ("time", "words", "mistakes")  # mistakes: only the words you get wrong
COUNTS = {"time": (15, 30, 60, 120), "words": (10, 25, 50, 100), "mistakes": (10, 25, 50, 100)}
ADAPTIVE = ("off", "normal", "focus")


def _base_dir(env: str, fallback: str) -> str:
    home = os.environ.get("DRUKAR_HOME")
    if home:
        return home
    return os.path.join(os.environ.get(env) or os.path.expanduser(fallback), "drukar")


def config_path() -> str:
    return os.path.join(_base_dir("XDG_CONFIG_HOME", "~/.config"), "config.json")


def stats_path() -> str:
    return os.path.join(_base_dir("XDG_DATA_HOME", "~/.local/share"), "stats.json")


@dataclass
class Settings:
    mode: str = "words"
    word_count: int = 25
    time_limit: int = 30
    language: str = "ukrainian"
    punctuation: bool = False
    numbers: bool = False
    adaptive: str = "normal"

    @property
    def limit(self) -> int:
        return self.time_limit if self.mode == "time" else self.word_count

    @classmethod
    def load(cls, path: str) -> "Settings":
        settings = cls()
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            return settings
        if not isinstance(data, dict):
            return settings
        for field in fields(cls):
            value = data.get(field.name)
            if isinstance(value, type(getattr(settings, field.name))):
                setattr(settings, field.name, value)
        if settings.mode not in MODES:
            settings.mode = "words"
        if settings.adaptive not in ADAPTIVE:
            settings.adaptive = "normal"
        if settings.word_count < 1:
            settings.word_count = 25
        if settings.time_limit < 1:
            settings.time_limit = 30
        return settings

    def save(self, path: str, language: str) -> None:
        data = asdict(self)
        data["language"] = language
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
