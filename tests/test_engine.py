from drukar.engine import TypingTest


def type_text(test, text, start=0.0, step=0.1):
    t = start
    for ch in text:
        t += step
        if ch == " ":
            test.space(t)
        else:
            test.type_char(ch, t)
    return t


def test_words_mode_finishes_on_last_correct_word():
    test = TypingTest(["ab", "cd"], mode="words", limit=2)
    type_text(test, "ab cd")
    assert test.finished
    res = test.results()
    assert res.accuracy == 100
    assert res.mistyped_words == []
    assert res.wpm > 0


def test_mistake_marks_word_and_counts_first_slip_only():
    test = TypingTest(["abc", "de"], mode="words", limit=2)
    type_text(test, "xyc de")
    res = test.results()
    assert res.mistyped_words == ["abc"]
    blamed = [(exp, ok, counts) for exp, ok, counts in test.char_records() if not ok]
    assert blamed == [("a", False, True), ("b", False, False)]


def test_corrected_word_still_counts_as_error():
    test = TypingTest(["ab", "c"], mode="words", limit=2)
    t = type_text(test, "x")
    test.backspace(t + 0.1)
    type_text(test, "ab c", start=t + 0.2)
    assert test.finished
    assert test.words[0].correct and test.words[0].had_error
    assert test.results().mistyped_words == ["ab"]


def test_backspace_returns_only_into_wrong_word():
    test = TypingTest(["ab", "cd", "ef"], mode="words", limit=3)
    t = type_text(test, "ab ")
    test.backspace(t)
    assert test.idx == 1  # previous word is correct, stay put
    t = type_text(test, "xx ", start=t)
    test.backspace(t)
    assert test.idx == 1 and test.current.typed == "xx"


def test_time_mode_ends_after_limit_and_buffers_words():
    test = TypingTest(["a"] * 5, mode="time", limit=2, more=lambda n: ["b"] * n)
    assert len(test.words) >= 40
    type_text(test, "a a")
    test.tick(10.0)
    assert test.finished
    assert test.results().duration == 2


def test_apostrophe_variants_are_equivalent():
    test = TypingTest(["п'ять"], mode="words", limit=1)
    type_text(test, "п’ять")
    assert test.finished and test.results().accuracy == 100


def test_space_before_start_is_ignored():
    test = TypingTest(["a", "b"])
    test.space(0.1)
    assert test.idx == 0 and not test.started
