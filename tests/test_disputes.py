"""Disputed questions as first-class objects.

    “The trick is not finding the right answers, it's finding the right questions.”

The docket's rules — numbering, merging, when a question closes, what happens to the
ones that do not — are tested here without running a deliberation, then once through
the engine to show they hold in a real case.
"""
import json

import pytest

from avfd.claims import (
    committee_confidence,
    position_change,
    shift_of,
    stamp_claims,
    summarize_evidence,
    unfalsifiable,
)
from avfd.disputes import Docket
from avfd.engine import Committee
from avfd.models import (
    Claim,
    ConfidenceShift,
    DisputedQuestion,
    DisputeStatus,
    Evidence,
    EvidenceKind,
    EvidenceStance,
    Position,
    QuestionType,
    Revision,
)
from fakes import CodingFake, FakeAgent, FramingFake

PRECISION = "Does accepting digit-root subsection sequences reduce citation precision?"
RISK = "What level of citation risk is acceptable in a legal-answering system?"


def question(text: str, **kw) -> DisputedQuestion:
    return DisputedQuestion(question=text, **kw)


def position(recommendation: str, confidence: float = 0.8, falsification=("run the suite",)) -> Position:
    return Position(
        recommendation=recommendation,
        claims=[Claim(statement="s", reasoning="r", confidence=confidence,
                      falsification=list(falsification))],
    )


# --- the docket --------------------------------------------------------------

def test_questions_are_numbered_by_the_docket_not_by_the_member():
    docket = Docket()
    docket.add([question(PRECISION, id="Q99", raised_by=["someone-else"])], member="a", round_no=1)

    entry = docket.questions[0]
    assert entry.id == "Q1", "a member cannot renumber the docket"
    assert entry.raised_by == ["a"], "or put another member's name to a question"
    assert entry.round_raised == 1


def test_two_members_naming_the_same_dispute_produce_one_question():
    docket = Docket()
    docket.add([question(PRECISION, proposed_tests=["measure the corpus"])], member="a", round_no=1)
    docket.add([question(f"  {PRECISION.upper()}  ", proposed_tests=["diff the parsers"])],
               member="b", round_no=1)

    assert len(docket) == 1, "the same question asked twice is one question"
    assert docket.questions[0].raised_by == ["a", "b"]
    assert docket.questions[0].proposed_tests == ["measure the corpus", "diff the parsers"]


def test_an_empty_question_is_not_entered():
    docket = Docket()
    assert docket.add([question("   ")], member="a", round_no=1) == []
    assert len(docket) == 0


def test_evidence_moves_a_question_off_open():
    docket = Docket()
    docket.add([question(PRECISION)], member="a", round_no=1)

    docket.note_evidence([Evidence(kind=EvidenceKind.CORPUS_MEASUREMENT, finding="3.1% drop", answers="Q1")])
    assert docket.questions[0].status is DisputeStatus.EVIDENCE_OFFERED
    assert docket.questions[0].settled is False, "an artifact is not by itself an answer"


def test_a_question_closes_only_when_every_member_says_so():
    docket = Docket()
    docket.add([question(PRECISION), question(RISK)], member="a", round_no=1)

    docket.resolve({"a": ["Q1", "Q2"], "b": ["Q1"]}, participating=["a", "b"])
    assert docket.by_id("Q1").status is DisputeStatus.RESOLVED
    assert docket.by_id("Q2").status is DisputeStatus.OPEN, "one member cannot close a live question"


def test_closing_the_case_names_what_was_left_unsettled():
    docket = Docket()
    docket.add([question(PRECISION), question(RISK)], member="a", round_no=1)
    docket.resolve({"a": ["Q1"]}, participating=["a"])

    left = docket.close()
    assert [q.id for q in left] == ["Q2"]
    assert docket.by_id("Q2").status is DisputeStatus.UNRESOLVED
    assert [q.id for q in docket.unresolved] == ["Q2"]


def test_a_question_of_judgement_is_not_offered_to_the_evidence_phase():
    docket = Docket()
    docket.add([question(PRECISION), question(RISK, answerable_by_evidence=False)],
               member="a", round_no=1)

    assert [q.id for q in docket.testable] == ["Q1"]
    assert len(docket.live) == 2, "it is still a live disagreement, just not a testable one"


# --- claims, evidence, and movement ------------------------------------------

def test_claims_are_identified_by_member_and_round():
    stamped = stamp_claims("codex", 2, position("Adopt X"))
    assert [c.id for c in stamped.claims] == ["codex-r2-c1"]


def test_a_claim_with_no_stated_refutation_is_counted():
    positions = {
        "a": stamp_claims("a", 1, position("Adopt X", falsification=["the benchmark regresses"])),
        "b": stamp_claims("b", 1, position("Adopt Y", falsification=[])),
    }
    assert unfalsifiable(positions) == ["b-r1-c1"]


def test_position_confidence_is_derived_from_the_claims():
    assert position("Adopt X", confidence=0.6).confidence == 0.6
    assert Position(recommendation="Adopt X").confidence == 0.0


def test_a_change_of_mind_is_computed_not_reported():
    previous = position("Adopt X", confidence=0.9)
    revised = position("Adopt Y", confidence=0.5)
    revision = Revision(agent="a", position=revised, change_reason="the corpus measurement")

    change = position_change(revision, previous, opening=position("Adopt X"), round_no=2)
    assert change.changed is True
    assert change.moved_from_opening is True
    assert change.shift is ConfidenceShift.DECREASED
    assert change.confidence_before == 0.9 and change.confidence_after == 0.5
    assert change.reason == "the corpus measurement"


def test_a_member_that_reports_no_change_while_reversing_itself_is_recorded_as_changed():
    revision = Revision(agent="a", position=position("Adopt Y"), change_reason="")
    change = position_change(revision, position("Adopt X"), opening=position("Adopt X"), round_no=1)
    assert change.changed is True, "the positions decide, not the narration"


def test_returning_to_the_opening_position_is_not_a_move_from_it():
    revision = Revision(agent="a", position=position("Adopt X"))
    change = position_change(revision, position("Adopt Y"), opening=position("Adopt X"), round_no=2)
    assert change.changed is True and change.moved_from_opening is False


def test_confidence_shift_is_directional():
    assert shift_of(0.5, 0.9) is ConfidenceShift.INCREASED
    assert shift_of(0.9, 0.5) is ConfidenceShift.DECREASED
    assert shift_of(0.5, 0.5) is ConfidenceShift.UNCHANGED


def test_the_evidence_summary_counts_rather_than_characterizes():
    record = [
        Evidence(kind=EvidenceKind.TEST_RESULT, finding="passes", stance=EvidenceStance.SUPPORTS, command="pytest"),
        Evidence(kind=EvidenceKind.BENCHMARK, finding="slower", stance=EvidenceStance.UNDERCUTS),
        Evidence(kind=EvidenceKind.TEST_RESULT, finding="flaky", stance=EvidenceStance.INCONCLUSIVE),
    ]
    summary = summarize_evidence(record)

    assert summary.total == 3 and summary.reproducible == 1
    assert summary.supporting == 1 and summary.undercutting == 1 and summary.inconclusive == 1
    assert summary.by_kind == {"benchmark": 1, "test-result": 2}


def test_committee_confidence_covers_only_the_members_behind_the_recommendation():
    positions = {"a": position("X", 0.9), "b": position("X", 0.7), "c": position("Y", 0.2)}
    assert committee_confidence(positions, ["a", "b"]) == 0.8
    assert committee_confidence(positions, []) == 0.0


# --- through the engine ------------------------------------------------------

def bench(**kw):
    return [
        FramingFake("reasoner", "X", questions=[PRECISION, RISK], **kw),
        CodingFake("coder", "X", evidence=["3.1% of citations lose their pin"], answers="Q1", **kw),
    ]


@pytest.mark.asyncio
async def test_the_docket_is_built_before_the_evidence_is_gathered(tmp_path):
    agents = bench()
    report = await Committee(agents, min_quorum=2, root=tmp_path).consider(
        "problem", question_type=QuestionType.MIXED
    )

    assert [q.question for q in report.disputed_questions] == [PRECISION, RISK]
    # The investigator was handed the docket it was meant to answer.
    assert [q.id for q in agents[1].investigations[0].disputed_questions] == ["Q1", "Q2"]


@pytest.mark.asyncio
async def test_evidence_arrives_fastened_to_a_question_and_a_claim(tmp_path):
    report = await Committee(bench(), min_quorum=2, root=tmp_path).consider(
        "problem", question_type=QuestionType.MIXED
    )

    artifact = report.evidence[0]
    assert artifact.answers == "Q1"
    assert artifact.bears_on and artifact.bears_on[0].endswith("-c1")
    assert artifact.id == "E1"


@pytest.mark.asyncio
async def test_an_artifact_cannot_cite_a_question_that_was_never_raised(tmp_path):
    agents = [
        FramingFake("reasoner", "X", questions=[PRECISION]),
        CodingFake("coder", "X", evidence=["something"], answers="Q404"),
    ]
    report = await Committee(agents, min_quorum=2, root=tmp_path).consider(
        "problem", question_type=QuestionType.MIXED
    )

    assert report.evidence[0].answers == "", "a dangling citation is dropped, not honoured"


@pytest.mark.asyncio
async def test_an_unsettled_question_is_reported_as_unresolved(tmp_path):
    agents = [
        FramingFake("reasoner", "X", questions=[PRECISION, RISK], resolves=["Q1"]),
        CodingFake("coder", "X", evidence=["measured"], answers="Q1"),
    ]
    report = await Committee(agents, min_quorum=2, root=tmp_path).consider(
        "problem", question_type=QuestionType.MIXED
    )

    # Only the reasoner named Q1 as settled, so nothing closes.
    assert [q.id for q in report.unresolved_questions] == ["Q1", "Q2"]
    assert all(q.status is DisputeStatus.UNRESOLVED for q in report.unresolved_questions)


@pytest.mark.asyncio
async def test_a_question_every_member_settles_is_recorded_as_resolved(tmp_path):
    agents = [
        FramingFake("a", "X", questions=[PRECISION, RISK], resolves=["Q1"]),
        FramingFake("b", "X", questions=[], resolves=["Q1"]),
    ]
    report = await Committee(agents, min_quorum=2, root=tmp_path).consider(
        "problem", question_type=QuestionType.GENERAL_DELIBERATION
    )

    assert report.disputed_questions[0].status is DisputeStatus.RESOLVED
    assert [q.id for q in report.unresolved_questions] == ["Q2"]


@pytest.mark.asyncio
async def test_a_member_that_cannot_frame_costs_no_seat(tmp_path):
    class Mute(FramingFake):
        async def frame(self, context, problem, positions):
            raise RuntimeError("framing failed")

    agents = [Mute("a", "X", questions=[PRECISION]), FramingFake("b", "X", questions=[RISK])]
    report = await Committee(agents, min_quorum=2, root=tmp_path).consider("problem")

    assert "a" in report.participating_agents
    assert [q.question for q in report.disputed_questions] == [RISK]


@pytest.mark.asyncio
async def test_the_deliberation_record_is_persisted(tmp_path):
    report = await Committee(bench(), min_quorum=2, root=tmp_path).consider(
        "problem", question_type=QuestionType.MIXED
    )
    case_dir = tmp_path / ".avfd" / "cases" / report.case_id

    disputes = json.loads((case_dir / "round-01" / "disputes.json").read_text())
    assert [q["id"] for q in disputes] == ["Q1", "Q2"]
    assert (case_dir / "round-01" / "position-changes.json").is_file()

    saved = json.loads((case_dir / "report.json").read_text())
    assert len(saved["disputed_questions"]) == 2
    assert saved["evidence_summary"]["total"] == 1
    assert "opening_positions" in saved and "confidence" in saved


@pytest.mark.asyncio
async def test_the_outcome_page_reports_what_was_not_settled(tmp_path):
    from avfd.gui import render_outcome_page

    report = await Committee(bench(), min_quorum=2, root=tmp_path).consider(
        "problem", question_type=QuestionType.MIXED
    )
    page = render_outcome_page(report)

    assert "Disputed questions" in page
    assert PRECISION in page and RISK in page
    assert "were not settled by this deliberation" in page
