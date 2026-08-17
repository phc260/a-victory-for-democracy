"""End-to-end CLI tests with fake committee members, so no real agent is spawned."""
import json

import pytest
from typer.testing import CliRunner

from avfd import cli
from fakes import NoteFake

runner = CliRunner()


@pytest.fixture
def fake_committee(monkeypatch):
    monkeypatch.setattr(cli, "default_agents", lambda: [NoteFake("a"), NoteFake("b")])


def saved_problem(tmp_path):
    """The problem exactly as the engine recorded it."""
    cases = list((tmp_path / ".avfd" / "cases").iterdir())
    assert len(cases) == 1, cases
    return json.loads((cases[0] / "case.json").read_text())["problem"]


def test_argument_reaches_the_engine(tmp_path, fake_committee):
    result = runner.invoke(cli.app, ["consider", "a tangled problem", "--root", str(tmp_path)])
    assert result.exit_code == 0, result.output
    assert saved_problem(tmp_path) == "a tangled problem"


def test_multiline_file_reaches_the_engine_intact(tmp_path, fake_committee):
    problem = "First paragraph, with an apostrophe's quoting hazard.\n\nSecond paragraph: $HOME `backticks`."
    path = tmp_path / "problem.md"
    path.write_text(problem, encoding="utf-8")

    result = runner.invoke(cli.app, ["consider", "--file", str(path), "--root", str(tmp_path)])
    assert result.exit_code == 0, result.output
    assert saved_problem(tmp_path) == problem


def test_piped_stdin_reaches_the_engine(tmp_path, fake_committee):
    result = runner.invoke(cli.app, ["consider", "--root", str(tmp_path)], input="piped problem\n")
    assert result.exit_code == 0, result.output
    assert saved_problem(tmp_path) == "piped problem"


def test_gui_result_reaches_the_engine(tmp_path, fake_committee, monkeypatch):
    monkeypatch.setattr("avfd.gui.compose_problem", lambda initial="", **kw: "composed in the window")
    result = runner.invoke(cli.app, ["consider", "--gui", "--root", str(tmp_path)])
    assert result.exit_code == 0, result.output
    assert saved_problem(tmp_path) == "composed in the window"


def test_cancelling_the_composer_convenes_nothing(tmp_path, fake_committee, monkeypatch):
    monkeypatch.setattr("avfd.gui.compose_problem", lambda initial="", **kw: None)
    result = runner.invoke(cli.app, ["consider", "--gui", "--root", str(tmp_path)])
    assert result.exit_code == 0, result.output
    assert "Cancelled" in result.output
    assert not (tmp_path / ".avfd").exists(), "no case may be opened when the user cancels"


def test_missing_file_exits_two_without_convening(tmp_path, fake_committee):
    result = runner.invoke(cli.app, ["consider", "--file", str(tmp_path / "nope.md"), "--root", str(tmp_path)])
    assert result.exit_code == 2
    assert not (tmp_path / ".avfd").exists()


def test_the_roster_is_shown_before_the_problem_is_taken(tmp_path, fake_committee):
    result = runner.invoke(cli.app, ["consider", "a tangled problem", "--root", str(tmp_path)])
    assert "Committee in session" in result.output
    assert result.output.index("Committee in session") < result.output.index("Problem:")


def test_a_lost_quorum_is_refused_before_composing(tmp_path, monkeypatch):
    """You should learn a member is missing before writing the problem, not after."""
    from fakes import UnavailableFake
    monkeypatch.setattr(cli, "default_agents", lambda: [NoteFake("a"), UnavailableFake("b", "X")])

    def refuse_to_compose(*args, **kwargs):
        raise AssertionError("the composer must not open when quorum is already lost")

    monkeypatch.setattr("avfd.gui.compose_problem", refuse_to_compose)

    result = runner.invoke(cli.app, ["consider", "--gui", "--root", str(tmp_path)])
    assert result.exit_code == 2
    assert "quorum not met" in result.output.lower()
    assert "Unavailable" in result.output
    assert not (tmp_path / ".avfd").exists()


def test_receipt_is_printed_before_deliberation(tmp_path, fake_committee):
    result = runner.invoke(cli.app, ["consider", "a tangled problem", "--root", str(tmp_path)])
    assert "17 chars" in result.output and "a tangled problem" in result.output
