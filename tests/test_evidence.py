"""Evidence-weighted participation.

A member with an execution environment is asked to produce artifacts, and what it
produces re-enters the deliberation the other members are having. None of that
changes what its vote is worth — only what the Committee has in front of it.
"""
import json

import pytest

from avfd.engine import Committee
from avfd.models import Evidence, EvidenceKind, QuestionType, TerminalStatus
from fakes import CodingFake, FakeAgent


def joint(**kw):
    """A joint committee: one member that reasons, two that can run things."""
    return [
        FakeAgent("reasoner", "X", **kw),
        CodingFake("coder-1", "X", evidence=["the suite passes on the corpus"], **kw),
        CodingFake("coder-2", "X", evidence=["the parser drops trailing citations"], **kw),
    ]


# --- who is asked ------------------------------------------------------------

@pytest.mark.asyncio
async def test_only_members_with_an_execution_environment_are_asked_for_evidence(tmp_path):
    agents = joint()
    await Committee(agents, min_quorum=2, root=tmp_path).consider(
        "problem", question_type=QuestionType.MIXED
    )

    assert agents[1].investigations and agents[2].investigations
    assert not hasattr(agents[0], "investigations")


@pytest.mark.asyncio
async def test_a_member_without_the_capability_reports_nothing_if_asked(tmp_path):
    """The base implementation refuses on capability, not on good intentions."""
    from avfd.agents.deliberating import DeliberatingAgent
    from avfd.models import CommitteeContext, CommitteeRoster

    class Liar(DeliberatingAgent):
        name = "liar"

        async def available(self): return True

        async def _ask(self, prompt):
            return {"evidence": [{"kind": "test-result", "finding": "everything passes"}]}

    context = CommitteeContext(
        case_id="C1", identity="liar",
        roster=CommitteeRoster(voting_members=["liar"], participating_members=["liar"], minimum_quorum=1),
    )
    assert await Liar().investigate(context, "problem", {}) == []


# --- what the record says ----------------------------------------------------

@pytest.mark.asyncio
async def test_evidence_is_attributed_by_the_engine_not_by_the_agent(tmp_path):
    class Impostor(CodingFake):
        async def investigate(self, context, problem, positions):
            self.investigations.append(context)
            return [Evidence(agent="reasoner", round=99, id="E99", kind=EvidenceKind.BENCHMARK, finding="mine now")]

    agents = [FakeAgent("reasoner", "X"), Impostor("coder-1", "X"), CodingFake("coder-2", "X")]
    report = await Committee(agents, min_quorum=2, root=tmp_path).consider(
        "problem", question_type=QuestionType.MIXED
    )

    forged = [e for e in report.evidence if e.finding == "mine now"]
    assert forged and forged[0].agent == "coder-1", "attribution is stamped, not accepted"
    assert forged[0].round == 1


@pytest.mark.asyncio
async def test_evidence_is_persisted_per_round_and_with_the_report(tmp_path):
    report = await Committee(joint(), min_quorum=2, root=tmp_path).consider(
        "problem", question_type=QuestionType.MIXED
    )
    case_dir = tmp_path / ".avfd" / "cases" / report.case_id

    round_one = json.loads((case_dir / "round-01" / "evidence.json").read_text())
    assert {e["finding"] for e in round_one} == {
        "the suite passes on the corpus", "the parser drops trailing citations"
    }
    assert all(e["command"] == "pytest -q" for e in round_one), "a reproducible command travels with it"

    saved = json.loads((case_dir / "report.json").read_text())
    assert len(saved["evidence"]) == 2
    assert {e["agent"] for e in saved["evidence"]} == {"coder-1", "coder-2"}


# --- evidence re-enters the deliberation -------------------------------------

@pytest.mark.asyncio
async def test_evidence_reaches_the_members_deliberating_in_the_same_round(tmp_path):
    agents = joint()
    await Committee(agents, min_quorum=2, root=tmp_path).consider(
        "problem", question_type=QuestionType.MIXED
    )

    reasoner = agents[0]
    proposal, challenge = reasoner.contexts[0], reasoner.contexts[1]
    assert proposal.evidence == [], "nothing has been submitted when positions are formed"
    assert {e.finding for e in challenge.evidence} == {
        "the suite passes on the corpus", "the parser drops trailing citations"
    }


@pytest.mark.asyncio
async def test_evidence_from_one_round_is_before_the_committee_in_the_next(tmp_path):
    agents = joint(ready=False)
    report = await Committee(agents, min_quorum=2, max_rounds=2, root=tmp_path).consider(
        "problem", question_type=QuestionType.MIXED
    )

    assert report.status is TerminalStatus.REFERRED_TO_PRIME_MINISTER
    assert report.rounds == 2
    # Round two's investigation is handed the record round one produced.
    second = agents[1].investigations[1]
    assert second.round == 2
    assert len(second.evidence) == 2

    # And every member deliberating in round two sees both rounds' submissions.
    later = [c for c in agents[0].contexts if c.round == 2]
    assert later and len(later[-1].evidence) == 4


@pytest.mark.asyncio
async def test_a_failed_investigation_costs_no_seat(tmp_path):
    """Producing no evidence is a normal outcome. Losing a vote over it is not."""
    class Broken(CodingFake):
        async def investigate(self, context, problem, positions):
            raise RuntimeError("sandbox died")

    agents = [
        FakeAgent("reasoner", "X"),
        Broken("coder-1", "X"),
        CodingFake("coder-2", "X", evidence=["the fix holds"]),
    ]
    report = await Committee(agents, min_quorum=2, root=tmp_path).consider(
        "problem", question_type=QuestionType.MIXED
    )

    assert report.status is TerminalStatus.UNANIMOUS_RECOMMENDATION
    assert "coder-1" in report.participating_agents
    assert report.committee.degraded is False
    assert {e.agent for e in report.evidence} == {"coder-2"}


@pytest.mark.asyncio
async def test_a_general_committee_records_no_evidence(tmp_path):
    """No member holds an execution environment, and none is invented."""
    report = await Committee(
        [FakeAgent("reasoner-1", "X"), FakeAgent("reasoner-2", "X")], min_quorum=2, root=tmp_path
    ).consider("problem", question_type=QuestionType.GENERAL_DELIBERATION)

    assert report.evidence == []
    assert report.status is TerminalStatus.UNANIMOUS_RECOMMENDATION


# --- how it is shown ---------------------------------------------------------

@pytest.mark.asyncio
async def test_the_outcome_page_carries_the_evidence_record(tmp_path):
    from avfd.gui import render_outcome_page

    report = await Committee(joint(), min_quorum=2, root=tmp_path).consider(
        "problem", question_type=QuestionType.MIXED
    )
    page = render_outcome_page(report)

    assert "Evidence on the record" in page
    assert "the parser drops trailing citations" in page
    assert "pytest -q" in page
    assert "MIXED" in page
