"""Choosing the committee from the question.

The reading is a heuristic and is treated as one: it is printed before the Committee
sits and can always be overridden. What is pinned here is the *default* — an
unrecognized question belongs to the reasoning models, not to whichever agent
happens to hold a repository.
"""
import pytest
from typer.testing import CliRunner

from avfd import cli
from avfd.models import QuestionType
from avfd.question import classify, stated
from fakes import CodingFake, FakeAgent

runner = CliRunner()


def test_a_design_question_goes_to_the_general_committee():
    assert classify(
        "Should we bundle the ML model or download it on first launch? What tradeoffs matter?"
    ).question_type is QuestionType.GENERAL_DELIBERATION


def test_a_coding_dispute_goes_to_the_engineering_committee():
    for problem in (
        "Which implementation is correct for the citation parser?",
        "Which patch fixes the bug in the retry loop?",
        "Is the reported crash reproducible on main?",
        "Which refactor is safer, and which is faster under the benchmark?",
    ):
        assert classify(problem).question_type is QuestionType.ENGINEERING, problem


def test_a_question_with_both_kinds_of_content_convenes_a_joint_committee():
    problem = (
        "Does this parser implementation behave correctly on the corpus, and what level "
        "of citation risk is acceptable in a legal-answering system?"
    )
    assert classify(problem).question_type is QuestionType.MIXED


def test_an_unrecognized_question_defaults_to_general_deliberation():
    classification = classify("hm")
    assert classification.question_type is QuestionType.GENERAL_DELIBERATION
    assert not classification.confident, "a default is not a finding"
    assert "default" in classification.rationale


def test_a_stated_question_type_is_not_second_guessed():
    classification = stated(QuestionType.ENGINEERING)
    assert classification.question_type is QuestionType.ENGINEERING
    assert classification.confident and not classification.automatic


# --- through the CLI ---------------------------------------------------------

@pytest.fixture
def bench(monkeypatch):
    """A joint bench: two members that reason, two that can run things."""
    agents = [
        FakeAgent("reasoner-1", "X"), FakeAgent("reasoner-2", "X"),
        CodingFake("coder-1", "X", evidence=["it passes"]), CodingFake("coder-2", "X"),
    ]
    monkeypatch.setattr(cli, "default_agents", lambda: agents)
    return agents


def sat(agents):
    return sorted(a.name for a in agents if a.contexts)


def test_an_explicit_question_type_selects_the_committee(tmp_path, bench):
    result = runner.invoke(
        cli.app,
        ["consider", "which patch fixes it", "-q", "engineering", "--root", str(tmp_path), "--max-rounds", "1"],
    )
    assert result.exit_code == 0, result.output
    assert "ENGINEERING" in result.output
    assert sat(bench) == ["coder-1", "coder-2"], "only the engineering chamber sat"


def test_the_committee_is_reformed_when_the_reading_differs_from_the_default(tmp_path, bench):
    result = runner.invoke(
        cli.app,
        ["consider", "which patch fixes the failing test?", "--root", str(tmp_path), "--max-rounds", "1"],
    )
    assert result.exit_code == 0, result.output
    assert "Provisional" in result.output
    assert "Committee convened" in result.output, "the wrong room is not left to answer"
    assert sat(bench) == ["coder-1", "coder-2"]


def test_the_reading_is_shown_before_the_committee_sits(tmp_path, bench):
    result = runner.invoke(
        cli.app, ["consider", "should we accept this tradeoff?", "--root", str(tmp_path), "--max-rounds", "1"]
    )
    assert result.exit_code == 0, result.output
    assert "Question type: GENERAL_DELIBERATION" in result.output
    assert sat(bench) == ["reasoner-1", "reasoner-2"], "the coding agents stood down"
