from drukar.charts import braille, nice_range, spread
from drukar.engine import Word
from drukar.ui import heat_style, latin_map, stack, word_segs, wrap


def test_braille_shape_and_owner():
    rows = braille([[0, 10], [10, 0]], 10, 3, 0, 10)
    assert len(rows) == 3 and all(len(r) == 10 for r in rows)
    owners = {o for r in rows for _, o in r if o is not None}
    assert owners == {0, 1}
    assert all(ch == " " or 0x2800 <= ord(ch) <= 0x28FF for r in rows for ch, _ in r)


def test_braille_single_value():
    rows = braille([[5]], 4, 2, 0, 10)
    assert any(ch != " " for r in rows for ch, _ in r)


def test_nice_range_and_spread():
    assert nice_range([43, 87]) == (40, 90)
    assert nice_range([]) == (0, 10)
    assert spread(3, 11) == [0, 5, 10]


def test_wrap_respects_width_and_extras():
    words = [Word("aaa"), Word("bb"), Word("cc", typed="ccxxx")]
    lines = wrap(words, 7, 3)
    assert lines == [[0, 1], [2]]


def test_word_segs_marks_wrong_and_extra():
    w = Word("abc", typed="axcd", submitted=True)
    segs = word_segs(w, current=False)
    assert [s for _, s in segs] == ["under", "err_under", "under", "warn"]
    assert "".join(ch for ch, _ in segs) == "abcd"


def test_stack_splits_free_space():
    assert stack(0, 10, [None, 4, None]) == [0, 3, 7]


def test_layout_hotkeys():
    m = latin_map()
    assert m["к"] == "r" and m["і"] == "s"


def test_heat_levels():
    assert heat_style(0.01, 0.03) == "heat0"
    assert heat_style(0.2, 0.03) == "err_chip"
