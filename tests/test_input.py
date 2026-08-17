import io
import sys

import pytest

from avfd.gui import strip_comments
from avfd.input import InputError, GuiUnavailableError, resolve_problem, summarize


def composer(text):
    """A stand-in for the GUI: records the prefill it was handed, returns `text`."""
    seen = {}

    def compose(initial):
        seen["initial"] = initial
        return text

    compose.seen = seen
    return compose


# --- precedence -------------------------------------------------------------

def test_explicit_argument_wins_over_file_and_stdin(tmp_path, monkeypatch):
    path = tmp_path / "p.md"
    path.write_text("from the file", encoding="utf-8")
    monkeypatch.setattr(sys, "stdin", io.StringIO("from stdin"))

    assert resolve_problem("from the argument", file=path, stdin_is_tty=False) == "from the argument"


def test_file_is_read(tmp_path):
    path = tmp_path / "p.md"
    path.write_text("  a problem\nwith two lines  \n", encoding="utf-8")
    assert resolve_problem(None, file=path, stdin_is_tty=True) == "a problem\nwith two lines"


def test_file_dash_reads_stdin(monkeypatch):
    from pathlib import Path
    monkeypatch.setattr(sys, "stdin", io.StringIO("piped via dash"))
    assert resolve_problem(None, file=Path("-"), stdin_is_tty=True) == "piped via dash"


def test_missing_file_is_reported(tmp_path):
    with pytest.raises(InputError) as exc:
        resolve_problem(None, file=tmp_path / "nope.md", stdin_is_tty=True)
    assert "nope.md" in str(exc.value)


def test_piped_stdin_is_used_when_not_a_tty(monkeypatch):
    monkeypatch.setattr(sys, "stdin", io.StringIO("piped problem"))
    assert resolve_problem(None, stdin_is_tty=False) == "piped problem"


def test_tty_stdin_is_not_consumed(monkeypatch):
    monkeypatch.setattr(sys, "stdin", io.StringIO("should not be read"))
    compose = composer("from the window")
    assert resolve_problem(None, stdin_is_tty=True, compose=compose) == "from the window"


# --- the composer -----------------------------------------------------------

def test_gui_flag_invokes_the_composer():
    compose = composer("composed text")
    assert resolve_problem(None, use_gui=True, compose=compose) == "composed text"


def test_gui_flag_beats_an_explicit_argument():
    compose = composer("composed text")
    assert resolve_problem("ignored", use_gui=True, compose=compose) == "composed text"


def test_composer_opens_on_an_interactive_terminal_with_no_input():
    compose = composer("composed text")
    assert resolve_problem(None, stdin_is_tty=True, compose=compose) == "composed text"


def test_composer_receives_the_prefill():
    compose = composer("x")
    resolve_problem(None, use_gui=True, compose=compose, initial="seed")
    assert compose.seen["initial"] == "seed"


def test_an_argument_can_seed_the_composer():
    """`consider "half a thought" --gui` should open prefilled, not blank."""
    compose = composer("finished thought")
    result = resolve_problem("half a thought", use_gui=True, compose=compose, initial="half a thought")
    assert compose.seen["initial"] == "half a thought"
    assert result == "finished thought"


def test_cancelling_is_distinct_from_empty():
    assert resolve_problem(None, use_gui=True, compose=lambda _: None) is None


def test_gui_requested_without_a_composer_is_an_error():
    with pytest.raises(GuiUnavailableError):
        resolve_problem(None, use_gui=True, compose=None)


# --- validation -------------------------------------------------------------

@pytest.mark.parametrize("blank", ["", "   ", "\n\n\t "])
def test_empty_input_is_rejected(blank):
    with pytest.raises(InputError):
        resolve_problem(blank)


def test_empty_composer_result_is_rejected():
    with pytest.raises(InputError):
        resolve_problem(None, use_gui=True, compose=lambda _: "   \n")


def test_no_input_at_all_names_the_alternatives():
    with pytest.raises(InputError) as exc:
        resolve_problem(None, stdin_is_tty=True, compose=None)
    message = str(exc.value)
    for route in ("--file", "stdin", "--gui"):
        assert route in message


# --- presentation -----------------------------------------------------------

def test_summarize_reports_size_and_first_line():
    out = summarize("first line\nsecond line")
    assert "2 lines" in out and "first line" in out


def test_summarize_truncates_a_long_first_line():
    out = summarize("x" * 500)
    assert "…" in out and len(out) < 200


def test_strip_comments_drops_template_lines():
    body = strip_comments("# a comment\nreal content\n  # indented comment\nmore")
    assert body.strip() == "real content\nmore"
