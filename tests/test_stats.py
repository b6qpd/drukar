import random

from drukar.engine import WordRecord
from drukar.generator import WordGenerator
from drukar.stats import StatsStore, word_key


def test_word_key_normalises():
    assert word_key("«Шановний,»") == "шановний"
    assert word_key("42") is None


def test_errors_raise_weight_and_persist(tmp_path):
    path = tmp_path / "stats.json"
    store = StatsStore(str(path))
    store.record_words("uk", [WordRecord("слово", True, None), WordRecord("мир", False, 200.0)])
    store.save()
    again = StatsStore(str(path))
    model = again.weight_model("uk")
    assert model.weight("слово") > 4
    assert model.weight("мир") == 1.0
    assert again.weak_word_count("uk") == 1


def test_clean_attempts_bring_weight_back_down(tmp_path):
    store = StatsStore(str(tmp_path / "s.json"))
    store.record_words("uk", [WordRecord("слово", True, None)])
    high = store.weight_model("uk").weight("слово")
    for _ in range(6):
        store.record_words("uk", [WordRecord("слово", False, None)])
    assert store.weight_model("uk").weight("слово") < high / 2


def test_weak_keys_need_enough_samples(tmp_path):
    store = StatsStore(str(tmp_path / "s.json"))
    store.record_chars("uk", [("ш", False, True)] * 3)
    assert store.weak_keys("uk") == []
    store.record_chars("uk", [("ш", False, True)] * 5 + [("а", True, True)] * 20)
    assert store.weak_keys("uk")[0][0] == "ш"


def test_corrupt_file_starts_fresh(tmp_path):
    path = tmp_path / "s.json"
    path.write_text("{not json")
    assert StatsStore(str(path)).history() == []


def test_generator_prefers_weak_words(tmp_path):
    store = StatsStore(str(tmp_path / "s.json"))
    store.record_words("uk", [WordRecord("важко", True, None)])
    pool = ["важко"] + [f"слово{i}" for i in range(19)]
    gen = WordGenerator(pool, store.weight_model("uk"), rng=random.Random(1))
    words = gen.take(2000)
    share = words.count("важко") / len(words)
    assert share > 2 / len(pool)  # well above the uniform 1/20


def test_focus_mode_mostly_weak_words(tmp_path):
    store = StatsStore(str(tmp_path / "s.json"))
    store.record_words("uk", [WordRecord(w, True, None) for w in ("а1", "б1", "в1")])
    pool = ["а1", "б1", "в1"] + [f"x{i}" for i in range(30)]
    gen = WordGenerator(pool, store.weight_model("uk"), adaptive="focus", rng=random.Random(2))
    words = gen.take(1000)
    assert sum(w in ("а1", "б1", "в1") for w in words) / len(words) > 0.6


def test_generator_off_is_uniform_and_no_immediate_repeats():
    gen = WordGenerator(["a", "b", "c"], None, adaptive="off", rng=random.Random(3))
    words = gen.take(300)
    assert all(a != b for a, b in zip(words, words[1:]))
