"""Question-dependent membership.

    Reasoning models govern by default; coding agents may deliberate and vote where
    executable evidence is central.

These tests pin the rule itself, not the current roster: they use anonymous members
so the franchise cannot be satisfied by naming a provider.
"""
import json

import pytest

from avfd.agents.prompting import committee_context_block, proposal_prompt
from avfd.engine import Committee
from avfd.appointment import CommitteePolicy
from avfd.franchise import select
from avfd.models import (
    AgentProfile,
    Capability,
    Chamber,
    CommitteeContext,
    QuestionType,
    TerminalStatus,
)
from avfd.voting import StrictMajority, Supermajority, Unanimity, status_for, tally_votes
from fakes import CodingFake, FakeAgent, NonDeliberatingFake, UnavailableFake

GENERAL = AgentProfile(capabilities=[Capability.DELIBERATE])
CODING = AgentProfile(capabilities=[
    Capability.DELIBERATE, Capability.REPOSITORY_ACCESS, Capability.TEST_EXECUTION,
])
PROFILES = {"reasoner-1": GENERAL, "reasoner-2": GENERAL, "coder-1": CODING, "coder-2": CODING}


def mixed_bench():
    """Two members that only reason, two that can also run things."""
    return [
        FakeAgent("reasoner-1", "X"), FakeAgent("reasoner-2", "X"),
        CodingFake("coder-1", "X"), CodingFake("coder-2", "X"),
    ]


# --- the rule, without an engine --------------------------------------------

def test_a_general_question_seats_the_members_with_no_execution_harness():
    selection = select(PROFILES, QuestionType.GENERAL_DELIBERATION)

    assert selection.seated == ["reasoner-1", "reasoner-2"]
    assert set(selection.excluded) == {"coder-1", "coder-2"}
    assert "bias" in selection.excluded["coder-1"], "the exclusion states its reason"
    assert not selection.fallback


def test_an_engineering_question_seats_the_members_that_can_produce_evidence():
    selection = select(PROFILES, QuestionType.ENGINEERING)

    assert selection.seated == ["coder-1", "coder-2"]
    assert set(selection.excluded) == {"reasoner-1", "reasoner-2"}
    assert "reproducible evidence" in selection.excluded["reasoner-1"]


def test_a_mixed_question_seats_a_joint_committee():
    selection = select(PROFILES, QuestionType.MIXED)

    assert selection.seated == ["reasoner-1", "reasoner-2", "coder-1", "coder-2"]
    assert selection.excluded == {}
    assert selection.chamber_members(Chamber.GENERAL) == ["reasoner-1", "reasoner-2"]
    assert selection.chamber_members(Chamber.ENGINEERING) == ["coder-1", "coder-2"]


def test_capability_alone_decides_the_chamber():
    """No agent declares which chamber it belongs to; the capability list decides."""
    assert AgentProfile(capabilities=[Capability.DELIBERATE]).chamber is Chamber.GENERAL
    assert AgentProfile(
        capabilities=[Capability.DELIBERATE, Capability.BENCHMARKING]
    ).chamber is Chamber.ENGINEERING


def test_an_agent_without_deliberation_capability_is_never_seated():
    profiles = {**PROFILES, "tool": AgentProfile(capabilities=[Capability.TEST_EXECUTION])}
    for question_type in QuestionType:
        selection = select(profiles, question_type)
        assert "tool" not in selection.seated
        assert "deliberation capability" in selection.excluded["tool"]


# --- when the preferred committee cannot be formed ---------------------------

# Widening the franchise is an authorisation, not a default. These tests pass it
# explicitly; `test_appointment.py` covers what happens when nobody authorised it.
FALLBACK = CommitteePolicy(allow_fallback=True)


def test_a_general_question_falls_back_rather_than_refusing_to_sit():
    selection = select(
        PROFILES, QuestionType.GENERAL_DELIBERATION,
        available={"coder-1", "coder-2"}, policy=FALLBACK,
    )

    assert selection.fallback is True
    assert "coder-1" in selection.seated
    assert "reasoner-1" in selection.seated, "an absent member keeps its seat rather than being written out"
    assert "cannot reach quorum on its own" in selection.note


def test_a_chamber_too_small_to_deliberate_widens_rather_than_answering_alone():
    """One member is not a committee. The other chamber joins, and the record says so."""
    profiles = {"reasoner-1": GENERAL, "coder-1": CODING, "coder-2": CODING}
    selection = select(profiles, QuestionType.GENERAL_DELIBERATION, quorum=2, policy=FALLBACK)

    assert selection.fallback is True
    assert selection.seated == ["reasoner-1", "coder-1", "coder-2"]
    assert selection.excluded == {}


def test_a_committee_with_nowhere_to_widen_reports_a_shortfall_not_a_fallback():
    """With no other chamber, a thin committee is a lost quorum, not a wrong room."""
    selection = select({"reasoner-1": GENERAL}, QuestionType.GENERAL_DELIBERATION, quorum=2)

    assert selection.seated == ["reasoner-1"]
    assert selection.fallback is False


def test_an_engineering_question_says_so_when_nothing_can_be_run():
    selection = select({"reasoner-1": GENERAL}, QuestionType.ENGINEERING, policy=FALLBACK)

    assert selection.seated == ["reasoner-1"]
    assert selection.fallback is True
    assert "unverified" in selection.note


def test_a_mixed_question_with_one_chamber_missing_is_recorded_as_incomplete():
    selection = select(PROFILES, QuestionType.MIXED, available={"coder-1", "coder-2"})

    assert selection.fallback is True
    assert "Joint committee incomplete" in selection.note


# --- the same rule, through the engine ---------------------------------------

@pytest.mark.asyncio
async def test_the_committee_is_reformed_for_each_question_type(tmp_path):
    committee = Committee(mixed_bench(), min_quorum=2, root=tmp_path)

    general = await committee.survey(QuestionType.GENERAL_DELIBERATION)
    engineering = await committee.survey(QuestionType.ENGINEERING)
    mixed = await committee.survey(QuestionType.MIXED)

    assert general.participating_members == ["reasoner-1", "reasoner-2"]
    assert engineering.participating_members == ["coder-1", "coder-2"]
    assert mixed.participating_members == ["reasoner-1", "reasoner-2", "coder-1", "coder-2"]
    assert mixed.joint is True and general.joint is False
    # Membership changed; the agents did not.
    assert general.attached_members == engineering.attached_members == mixed.attached_members


@pytest.mark.asyncio
async def test_a_coding_agent_deliberates_and_votes_on_an_engineering_question(tmp_path):
    agents = mixed_bench()
    report = await Committee(agents, min_quorum=2, root=tmp_path).consider(
        "which patch fixes it", question_type=QuestionType.ENGINEERING
    )

    assert report.participating_agents == ["coder-1", "coder-2"]
    assert set(report.recommendations) == {"coder-1", "coder-2"}
    assert all(a.contexts for a in agents[2:]), "coding agents deliberate, not merely execute"
    assert all(not a.contexts for a in agents[:2]), "the general chamber is not asked"


@pytest.mark.asyncio
async def test_the_question_type_is_persisted_with_the_case(tmp_path):
    report = await Committee(mixed_bench(), min_quorum=2, root=tmp_path).consider(
        "a tangled problem", question_type=QuestionType.MIXED
    )
    case_dir = tmp_path / ".avfd" / "cases" / report.case_id

    case = json.loads((case_dir / "case.json").read_text())
    assert case["question_type"] == "MIXED"
    assert case["committee"]["question_type"] == "MIXED"
    assert case["committee"]["joint"] is True
    assert case["committee"]["member_capabilities"]["coder-1"]

    saved = json.loads((case_dir / "report.json").read_text())
    assert saved["question_type"] == "MIXED"
    assert saved["committee"]["member_chambers"]["reasoner-1"] == "General deliberation"


@pytest.mark.asyncio
async def test_an_unavailable_member_of_the_seated_chamber_degrades_the_session(tmp_path):
    agents = [FakeAgent("reasoner-1", "X"), UnavailableFake("reasoner-2", "X"), CodingFake("coder-1", "X")]
    roster = await Committee(agents, min_quorum=1, root=tmp_path).survey(
        QuestionType.GENERAL_DELIBERATION
    )

    assert roster.degraded is True, "an enfranchised member that is absent is an empty seat"
    assert roster.unavailable_members == ["reasoner-2"]
    assert "coder-1" in roster.excluded_members, "a member the question does not enfranchise is not an empty seat"
    assert roster.attendance == "1/2"


@pytest.mark.asyncio
async def test_a_non_deliberating_agent_is_excluded_whatever_the_question(tmp_path):
    agents = [*mixed_bench(), NonDeliberatingFake("tool", "X")]
    committee = Committee(agents, min_quorum=2, root=tmp_path)
    for question_type in QuestionType:
        roster = await committee.survey(question_type)
        assert "tool" not in roster.voting_members
        assert "tool" in roster.attached_members


# --- evidence buys relevance, never weight -----------------------------------

def test_execution_capability_does_not_increase_voting_weight():
    """Two reasoners outvote one coding agent, whatever it ran."""
    tally = tally_votes({"coder-1": "Ship it", "reasoner-1": "Hold", "reasoner-2": "Hold"})

    assert tally.majority_members == ["reasoner-1", "reasoner-2"]
    assert tally.dissenting_members == ["coder-1"]
    assert tally.majority_recommendation == "Hold"


def test_a_member_carries_one_vote_however_much_evidence_it_brought():
    single = tally_votes({"coder-1": "Ship it", "reasoner-1": "Hold"})
    assert single.majority_members == [], "one against one carries nothing"
    assert set(single.dissenting_members) == {"coder-1", "reasoner-1"}


# --- N members, and no assumption of simple majority -------------------------

def test_the_protocol_counts_any_number_of_members():
    recommendations = {f"m{i}": ("A" if i < 4 else "B") for i in range(7)}
    tally = tally_votes(recommendations)

    assert len(tally.majority_members) == 4 and len(tally.dissenting_members) == 3
    assert tally.majority_recommendation == "A"


def test_the_threshold_is_a_decision_rule_not_a_constant():
    votes = {"a": "A", "b": "A", "c": "B"}

    assert tally_votes(votes, rule=StrictMajority()).majority_members == ["a", "b"]
    assert tally_votes(votes, rule=Supermajority(2 / 3)).majority_members == ["a", "b"]
    assert tally_votes(votes, rule=Supermajority(0.9)).majority_members == []
    assert tally_votes(votes, rule=Unanimity()).majority_members == []
    assert tally_votes(votes, rule=Unanimity()).decision_rule == "unanimity"


@pytest.mark.asyncio
async def test_the_engine_honours_a_stricter_rule(tmp_path):
    agents = [FakeAgent("a", "A"), FakeAgent("b", "A"), FakeAgent("c", "B")]
    report = await Committee(
        agents, min_quorum=2, root=tmp_path, decision_rule=Unanimity()
    ).consider("problem")

    assert report.status is TerminalStatus.SPLIT_RECOMMENDATION, "2-1 does not carry under unanimity"
    assert report.tally.decision_rule == "unanimity"


# --- what the members are told ----------------------------------------------

def context_for(roster, identity, profile):
    return CommitteeContext(case_id="C1", identity=identity, roster=roster, profile=profile)


@pytest.mark.asyncio
async def test_every_member_is_told_the_question_type_and_why_it_is_seated(tmp_path):
    roster = await Committee(mixed_bench(), min_quorum=2, root=tmp_path).survey(QuestionType.ENGINEERING)
    block = committee_context_block(context_for(roster, "coder-1", CODING))

    assert "Question type:\n- ENGINEERING" in block
    assert "Why this Committee was convened:" in block
    assert "Your capabilities:" in block and "test-execution" in block
    assert "execution environment" in block


@pytest.mark.asyncio
async def test_a_member_is_told_that_capability_confers_no_extra_weight(tmp_path):
    roster = await Committee(mixed_bench(), min_quorum=2, root=tmp_path).survey(QuestionType.MIXED)
    for identity, profile in (("coder-1", CODING), ("reasoner-1", GENERAL)):
        block = committee_context_block(context_for(roster, identity, profile))
        assert "Every seated member carries one vote." in block
        assert "the ability to modify code confers no additional authority" in block


@pytest.mark.asyncio
async def test_a_member_with_no_execution_environment_is_told_not_to_claim_results(tmp_path):
    roster = await Committee(mixed_bench(), min_quorum=2, root=tmp_path).survey(QuestionType.MIXED)
    prompt = proposal_prompt(context_for(roster, "reasoner-1", GENERAL), "the problem")

    assert "no repository, no shell, no test runner" in prompt
    assert "as though you had" in prompt


@pytest.mark.asyncio
async def test_a_fallback_committee_is_told_it_is_the_wrong_room(tmp_path):
    agents = [UnavailableFake("reasoner-1", "X"), CodingFake("coder-1", "X")]
    roster = await Committee(agents, min_quorum=1, root=tmp_path, policy=FALLBACK).survey(
        QuestionType.GENERAL_DELIBERATION
    )
    block = committee_context_block(context_for(roster, "coder-1", CODING))

    assert roster.franchise_fallback is True
    assert "COMMITTEE STATUS: FALLBACK MEMBERSHIP" in block


# --- a Committee of one -------------------------------------------------------
#
# A deployment holds one member with no execution harness and two with one. That is
# not a deficient Committee: it is three different committees, one per question type,
# and on a question of judgement it is a room of one.

def deployment():
    """One general-purpose deliberator, two members that can run things."""
    return [FakeAgent("reasoner-1", "X"), CodingFake("coder-1", "X"), CodingFake("coder-2", "X")]


@pytest.mark.asyncio
async def test_one_general_member_is_a_committee_for_a_question_of_judgement(tmp_path):
    """A single enfranchised member sits, rather than the question being refused."""
    roster = await Committee(deployment(), root=tmp_path).survey(QuestionType.GENERAL_DELIBERATION)

    assert roster.participating_members == ["reasoner-1"]
    assert roster.has_quorum, "one enfranchised member is enough to hear the question"
    assert roster.sole_member is True
    assert roster.degraded is False, "an unseated member is not an empty seat"
    assert roster.franchise_fallback is False, "the preferred chamber did sit"
    assert set(roster.excluded_members) == {"coder-1", "coder-2"}


@pytest.mark.asyncio
async def test_no_member_is_seated_merely_to_make_up_the_numbers(tmp_path):
    """The coding agents are available and still stand down: size is not a reason."""
    committee = Committee(deployment(), root=tmp_path)

    general = await committee.survey(QuestionType.GENERAL_DELIBERATION)
    engineering = await committee.survey(QuestionType.ENGINEERING)
    mixed = await committee.survey(QuestionType.MIXED)

    assert general.participating_members == ["reasoner-1"]
    assert engineering.participating_members == ["coder-1", "coder-2"]
    assert mixed.participating_members == ["reasoner-1", "coder-1", "coder-2"]
    assert mixed.joint is True


@pytest.mark.asyncio
async def test_a_room_of_one_is_referred_upward_not_reported_unanimous(tmp_path):
    """The one thing a sole member cannot report is that the Committee agreed."""
    report = await Committee(deployment(), root=tmp_path).consider(
        "problem", question_type=QuestionType.GENERAL_DELIBERATION
    )

    assert report.participating_agents == ["reasoner-1"]
    assert report.status is TerminalStatus.REFERRED_TO_PRIME_MINISTER
    assert report.status is not TerminalStatus.UNANIMOUS_RECOMMENDATION
    assert report.committee.sole_member is True
    assert report.recommendations == {"reasoner-1": "X"}, "the advice itself survives intact"


def test_unanimity_among_one_member_is_not_unanimity():
    """Every decision rule says one member carries the room. None of them is a Committee."""
    for rule in (StrictMajority(), Supermajority(2 / 3), Unanimity()):
        tally = tally_votes({"reasoner-1": "Ship it"}, rule=rule)
        assert tally.majority_members == ["reasoner-1"], "the arithmetic is unchanged"
        assert status_for(tally) is TerminalStatus.REFERRED_TO_PRIME_MINISTER


@pytest.mark.asyncio
async def test_a_sole_member_is_told_it_is_sitting_alone(tmp_path):
    roster = await Committee(deployment(), root=tmp_path).survey(QuestionType.GENERAL_DELIBERATION)
    block = committee_context_block(context_for(roster, "reasoner-1", GENERAL))

    assert "COMMITTEE STATUS: SOLE MEMBER" in block
    assert "One member is not a Committee" in block
    assert "Do not write as though the Committee" in block
