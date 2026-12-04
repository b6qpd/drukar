import random

from drukar.config import Settings
from drukar.session import Session, moving_average, overview
from drukar.stats import StatsStore

LANGS = {"test": ["ab", "cd", "ef", "gh"], "other": ["xy", "zw"]}


def make(tmp_path, **kw):
    settings = Settings(language="test", **kw)
    store = StatsStore(str(tmp_path / "stats.json"))
    return Session(settings, store, config_file=str(tmp_path / "config.json"),
                   rng=random.Random(0), languages=LANGS)


def finish_test(session, mistake=False):
    t = 0.0
    for i, w in enumerate(session.test.words):
        text = w.target
        if mistake and i == 0:
            text = "q" + text[1:]
        for ch in text:
            t += 0.1
            session.test.type_char(ch, t)
        t += 0.1
        if not session.test.finished:
            session.test.space(t)
    assert session.test.finished
    return session.finish()


def test_finish_records_history_and_weights(tmp_path):
    s = make(tmp_path, word_count=10)
    summary = finish_test(s, mistake=True)
    assert summary.recorded and summary.test_number == 1
    assert summary.mistakes == 2  # the wrong letter and the space after the wrong word
    word, weight = summary.mistyped[0]
    assert weight > 1
    assert (tmp_path / "stats.json").exists()
    # finishing twice must not record twice
    s.finish()
    assert len(s.store.history("test")) == 1


def test_personal_best_flag(tmp_path):
    s = make(tmp_path, word_count=10)
    assert not finish_test(s).is_best  # nothing to beat yet
    s.store.data["history"][-1]["wpm"] = 1.0
    s.new_test()
    assert finish_test(s).is_best


def test_change_cycles_and_saves(tmp_path):
    s = make(tmp_path)
    s.change("mode")
    assert s.settings.mode == "time" and s.test.mode == "time"
    s.change("language")
    assert s.language == "other"
    loaded = Settings.load(str(tmp_path / "config.json"))
    assert loaded.mode == "time" and loaded.language == "other"


def test_abandoned_test_still_teaches(tmp_path):
    s = make(tmp_path)
    s.test.type_char("q", 0.1)
    s.test.type_char("q", 0.2)
    s.test.space(0.3)
    s.new_test()
    assert s.store.weak_word_count("test") == 1
    assert s.store.history("test") == []


def test_repeat_keeps_words(tmp_path):
    s = make(tmp_path, word_count=10)
    before = [w.target for w in s.test.words]
    s.new_test(repeat=True)
    assert [w.target for w in s.test.words] == before


def test_unknown_language_falls_back(tmp_path):
    settings = Settings(language="nope")
    s = Session(settings, StatsStore(str(tmp_path / "s.json")), languages=LANGS)
    assert s.language == "test"


def test_overview_and_average():
    hist = [{"wpm": float(i), "acc": 90.0, "dur": 10, "mode": "words", "limit": 25} for i in range(12)]
    ov = overview(hist)
    assert ov.tests == 12 and ov.best["wpm"] == 11
    assert ov.first_avg is not None and ov.last_avg > ov.first_avg
    assert moving_average([1, 2, 3], 2) == [1, 1.5, 2.5]
