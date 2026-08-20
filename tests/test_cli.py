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


def case_dir(tmp_path):
    cases = list((tmp_path / ".avfd" / "cases").iterdir())
    assert len(cases) == 1, cases
    return cases[0]


def saved_case(tmp_path):
    return (case_dir(tmp_path) / "case.json").read_text()


def saved_report(tmp_path):
    return (case_dir(tmp_path) / "report.json").read_text()


def saved_problem(tmp_path):
    """The problem exactly as the engine recorded it."""
    return json.loads(saved_case(tmp_path))["problem"]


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

    result = runner.invoke(cli.app, [
        "consider", "--gui", "--quorum", "2", "--question-type", "general", "--root", str(tmp_path),
    ])
    assert result.exit_code == 2
    assert "no committee could be formed" in result.output.lower()
    assert "referred to the Prime Minister" in result.output
    assert "Unavailable" in result.output
    assert not (tmp_path / ".avfd").exists()


def test_terminal_output_does_not_swallow_bracketed_text():
    """Rich reads a lowercase bracketed word as a style tag and eats it.

    Everything printed here is written by an agent, so anything unescaped is a hole
    in the record: the evidence kind vanished this way once already.
    """
    from io import StringIO

    from rich.console import Console

    from avfd.cli import print_outcome
    from avfd.models import (
        Evidence,
        EvidenceKind,
        EvidenceStance,
        FinalReport,
        TerminalStatus,
    )

    report = FinalReport(
        case_id="C1",
        problem="p",
        status=TerminalStatus.UNANIMOUS_RECOMMENDATION,
        rounds=1,
        participating_agents=["a"],
        recommendations={"a": "Adopt the [dim]bracketed[/dim] option"},
        rationale="r",
        evidence=[Evidence(
            id="E1", agent="a", round=1, kind=EvidenceKind.TEST_RESULT,
            stance=EvidenceStance.SUPPORTS, finding="the suite passes",
        )],
    )

    buffer = StringIO()
    print_outcome(Console(file=buffer, width=200, no_color=True), report)
    output = buffer.getvalue()

    assert "test-result" in output, "the evidence kind must survive rendering"
    assert "supports" in output
    assert "[dim]bracketed[/dim]" in output, "an agent's own words are not markup"


def test_receipt_is_printed_before_deliberation(tmp_path, fake_committee):
    result = runner.invoke(cli.app, ["consider", "a tangled problem", "--root", str(tmp_path)])
    assert "17 chars" in result.output and "a tangled problem" in result.output


# --- what this deployment insists on -----------------------------------------

def test_an_absent_provider_nobody_required_does_not_stop_a_case(tmp_path, monkeypatch):
    """AVFD sits with whoever is there. Absence is a missing capability, not a fault."""
    monkeypatch.delenv(cli.REQUIRED_MEMBERS_ENV, raising=False)
    monkeypatch.setattr(cli, "default_agents", lambda: [NoteFake("a")])

    result = runner.invoke(cli.app, ["consider", "a problem", "--root", str(tmp_path)])

    assert result.exit_code == 0, result.output
    assert "SOLE MEMBER" in result.output, "a room of one says so"


def test_a_required_member_that_is_not_there_stops_the_case(tmp_path, monkeypatch):
    """The one exception: a member the operator named must actually turn up."""
    monkeypatch.setenv(cli.REQUIRED_MEMBERS_ENV, "b, c")
    monkeypatch.setattr(cli, "default_agents", lambda: [NoteFake("a"), NoteFake("b")])

    result = runner.invoke(cli.app, ["consider", "a problem", "--root", str(tmp_path)])

    assert result.exit_code == 2
    assert "Required member(s) not participating: c" in result.output
    assert not (tmp_path / ".avfd").exists(), "nothing is recorded for a case that never sat"


def test_a_provisional_committee_does_not_fail_a_member_it_never_seated(tmp_path, monkeypatch):
    """Under `auto` the room is not known until the problem is read.

    A required member the *final* question does not enfranchise has not failed to turn
    up, and must not stop a case it was never entitled to sit on.
    """
    from fakes import CodingFake

    monkeypatch.setenv(cli.REQUIRED_MEMBERS_ENV, "coder")
    monkeypatch.setattr(cli, "default_agents", lambda: [NoteFake("a"), CodingFake("coder")])

    result = runner.invoke(cli.app, [
        "consider", "Does the failing test reproduce on main, and which patch fixes it?",
        "--root", str(tmp_path),
    ])

    assert result.exit_code == 0, result.output
    assert "ENGINEERING" in result.output, "the engineering room seats the required member"


# --- the deployment's standing appointment policy -----------------------------

ENGINEERING_PROBLEM = "Does the failing test reproduce on main, and which patch fixes it?"


def coding_bench():
    """The engineering-capable agents this deployment actually attaches."""
    from fakes import CodingFake
    return [
        CodingFake("codex", "Take patch A"),
        CodingFake("claude", "Take patch A", evidence=["patch A fixes it; patch B does not"]),
    ]


def test_the_implementation_agent_is_a_witness_not_a_member(tmp_path, monkeypatch):
    """Capability determines who may serve. Policy determines who does serve."""
    monkeypatch.setattr(cli, "default_agents", coding_bench)

    result = runner.invoke(cli.app, ["consider", ENGINEERING_PROBLEM, "--root", str(tmp_path)])
    assert result.exit_code == 0, result.output

    case = json.loads(saved_case(tmp_path))
    assert case["agents"] == ["codex"], "the seat"
    assert case["witnesses"] == ["claude"], "the witness box"
    assert "Witness" in result.output
    assert case["committee"]["executors"] == ["claude"]


def test_a_witness_is_not_invoked_until_it_is_summoned(tmp_path, monkeypatch):
    """An ordinary proceeding spends nobody's context but the Committee's."""
    bench = coding_bench()
    monkeypatch.setattr(cli, "default_agents", lambda: bench)
    witness = next(a for a in bench if a.name == "claude")

    result = runner.invoke(cli.app, ["consider", ENGINEERING_PROBLEM, "--root", str(tmp_path)])
    report = json.loads(saved_report(tmp_path))

    assert result.exit_code == 0, result.output
    assert witness.investigations == [], "available, and never called"
    assert report["evidence"] == []
    assert json.loads(saved_case(tmp_path))["summoned_witnesses"] == []


def test_the_witness_evidence_reaches_the_record_without_a_vote(tmp_path, monkeypatch):
    bench = coding_bench()
    monkeypatch.setattr(cli, "default_agents", lambda: bench)
    witness = next(a for a in bench if a.name == "claude")

    result = runner.invoke(cli.app, [
        "consider", ENGINEERING_PROBLEM, "--summon", "claude", "--root", str(tmp_path),
    ])
    report = json.loads(saved_report(tmp_path))

    assert witness.investigations, "summoned, and therefore invoked"
    assert [e["agent"] for e in report["evidence"]] == ["claude"]
    assert "patch A fixes it" in result.output
    assert list(report["recommendations"]) == ["codex"], "evidence is not a vote"


def test_the_prime_minister_may_appoint_the_implementation_agent(tmp_path, monkeypatch):
    """A default policy, not an intrinsic limitation."""
    monkeypatch.setattr(cli, "default_agents", coding_bench)

    result = runner.invoke(cli.app, [
        "consider", ENGINEERING_PROBLEM, "--allow-member", "claude", "--root", str(tmp_path),
    ])
    assert result.exit_code == 0, result.output

    case = json.loads(saved_case(tmp_path))
    assert case["agents"] == ["codex", "claude"]
    assert case["witnesses"] == []
    assert "Appointed by the Prime Minister" in result.output


def test_a_member_may_be_recused_from_one_case(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "default_agents", coding_bench)

    result = runner.invoke(cli.app, [
        "consider", ENGINEERING_PROBLEM, "--recuse", "codex",
        "--allow-member", "claude", "--root", str(tmp_path),
    ])
    assert result.exit_code == 0, result.output

    case = json.loads(saved_case(tmp_path))
    assert case["agents"] == ["claude"], "the recused member stood down; the appointed one sat"
    assert "recused" in case["policy"]["excluded_members"]["codex"]


def test_doctor_reports_standing_alongside_capability(monkeypatch):
    monkeypatch.setattr(cli, "default_agents", coding_bench)
    monkeypatch.setattr(cli, "all_adapters", coding_bench)

    result = runner.invoke(cli.app, ["doctor", "--question-type", "engineering"])

    assert result.exit_code == 0, result.output
    assert "not appointed" in result.output
    assert "Capability determines who may serve" in result.output


def test_a_collapsed_sitting_tells_the_operator_what_failed_and_where_to_read_it(tmp_path, monkeypatch):
    """The terminal is where this is first read, so the diagnosis has to survive to it.

    Including the brackets: an adapter's message is provider text like any other, and
    rich eats a lowercase bracketed word as a style tag.
    """
    from fakes import FakeAgent

    class Failing(FakeAgent):
        async def revise(self, context, problem, own, challenges):
            raise ValueError("did not return valid JSON [see stdout] near line 3")

    monkeypatch.setattr(cli, "default_agents", lambda: [NoteFake("a"), Failing("b", "X")])

    # Wide, so the assertions are about what was printed rather than where rich wrapped it.
    result = runner.invoke(cli.app, [
        "consider", "a problem", "--quorum", "2", "--question-type", "general", "--root", str(tmp_path),
    ], env={"COLUMNS": "200"})

    assert result.exit_code == 2
    assert "b failed during revision" in result.output
    assert "ValueError: did not return valid JSON [see stdout] near line 3" in result.output, \
        "the adapter's own words, escaped rather than swallowed"
    assert "membership.json" in result.output
    assert str(case_dir(tmp_path)) in result.output

    record = json.loads((case_dir(tmp_path) / "membership.json").read_text())
    withdrawn = [e for e in record["events"] if e["event"] == "withdrawn"]
    assert [(e["member"], e["round"], e["phase"]) for e in withdrawn] == [("b", 1, "revision")]
    assert record["roster"]["participating_members"] == ["a"]
