# drukar

A terminal typing trainer in the spirit of monkeytype. It remembers the words and
keys you get wrong and brings them back more often until you type them cleanly.

## Contents

- [Install and run](#install-and-run)
- [Keys](#keys)
- [How words are picked](#how-words-are-picked)
- [Screens](#screens)
- [Settings and files](#settings-and-files)
- [Command line](#command-line)
- [Development](#development)

## Install and run

Python 3.9+ and no other dependencies.

```sh
pipx install .        # or: pip install --user .
drukar
```

Without installing: `python3 -m drukar` from the project folder.

## Keys

| Key | Where | Action |
| --- | --- | --- |
| letters, space | typing | type; space moves to the next word |
| backspace | typing | delete a letter; steps back into the previous word only if it has a mistake |
| ctrl+backspace, ctrl+w, alt+backspace | typing | delete the whole word |
| tab | typing, stats | new test |
| esc | typing, results | settings menu |
| enter | results | next test |
| r / s | results | repeat the same words / statistics |
| ← → | stats | switch language |
| ctrl+c | anywhere | quit |

Letter shortcuts work in the Ukrainian layout too (`к` on the r key means `r`).

In the menu: type to filter, ↑↓ to move, ←→ or enter to change a value.

## How words are picked

Every word has a sampling weight, starting at 1:

- **Mistakes.** Each attempt updates an error score (a moving average, so recent
  attempts count most). A word you mistyped once comes back about five times as
  often; clean attempts bring it back down.
- **Slow words.** Words typed noticeably slower than your median speed get a bonus.
- **Weak keys.** Words that contain the keys you miss most often get a bonus. Only
  the first wrong key in a word is blamed, since the following ones are usually
  wrong because the input is out of step.

The `adaptive` setting controls this: `off` picks words uniformly, `normal` uses the
weights, `focus` takes about 70% of the words from your weak set.

**Mistakes mode** (`mode mistakes`) goes further: the test is made only of the words
you have been getting wrong (those with a high error score), the worst ones most
often. Typing a word cleanly lowers its score, so it drops out of the set after a few
clean attempts. Until you have mistyped anything the mode falls back to regular words
and says so in the frame title. Numbers are left out in this mode.

An abandoned test (tab in the middle) still updates word and key statistics, but
does not add a result to the history.

## Screens

- **Typing:** only the text, three lines at a time; the frame title shows the words
  done or the seconds left.
- **Results:** wpm, accuracy, raw speed and consistency, a per-second speed chart,
  and the mistyped words with their new weights.
- **Statistics:** totals, a progress chart over recent tests, the words that trip
  you up and a heatmap of missed keys.

Everything is plain text: charts are drawn with braille characters, so they work in
any terminal with a Unicode font. The app uses the terminal's own background and
cursor; 256 colors look best, 16 and 8 colors also work.

## Settings and files

- Settings: `$XDG_CONFIG_HOME/drukar/config.json` (default `~/.config/drukar/`)
- Statistics: `$XDG_DATA_HOME/drukar/stats.json` (default `~/.local/share/drukar/`)

Set `DRUKAR_HOME` to keep both in one folder instead. Statistics are kept per
language and can be reset from the menu.

## Command line

```text
drukar [-l {english,ukrainian}] [-m {time,words,mistakes}] [-n N] [-a {off,normal,focus}]
       [--punctuation | --no-punctuation] [--numbers | --no-numbers] [--stats]
```

`-n` is the word count in words and mistakes modes and the number of seconds in time mode. Flags
change the saved settings, just like the menu. `--stats` prints a short summary and
exits.

## Development

```sh
python3 -m pytest
```

The code is split so that only `drukar/ui.py` touches curses:

- `engine.py`: one test (input handling, wpm, accuracy, consistency)
- `stats.py`: persistent per-word and per-key statistics and the weight model
- `generator.py`: weighted word picking, punctuation and numbers
- `session.py`: settings, tests and statistics tied together
- `charts.py`: braille line charts
- `ui.py`: the curses screens
