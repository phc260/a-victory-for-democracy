"""Appointment: capability determines who may serve, policy determines who does.

Anonymous members throughout, like `test_franchise.py`: a governance rule that could
be satisfied by naming a provider is not a rule. The deployment's own policy — which
provider it actually bars — is configuration, and is tested in `test_cli.py`.
"""
import json

import pytest

from avfd.agents.prompting import committee_context_block, evidence_prompt
from avfd.appointment import CommitteePolicy, DeliberationLimits
from avfd.engine import Committee
from avfd.franchise import select
from avfd.models import (
    AgentProfile,
    Appointment,
    Capability,
    CommitteeContext,
    QuestionType,
)
from avfd.storage import case_path
from fakes import CodingFake, FakeAgent, UnavailableFake

GENERAL = AgentProfile(capabilities=[Capability.DELIBERATE])
CODING = AgentProfile(capabilities=[
    Capability.DELIBERATE, Capability.REPOSITORY_ACCESS, Capability.TEST_EXECUTION,
    Capability.PATCH_AUTHORING,
])
PROFILES = {"reasoner-1": GENERAL, "coder-1": CODING, "coder-2": CODING}

# The standing policy under test: one capable engineering agent holds no seat.
RESERVED = "reserved for implementation work"
POLICY = CommitteePolicy(excluded_members={"coder-2": RESERVED})
# The same policy, having called the witness. Attendance is a decision, not a status.
SUMMONING = CommitteePolicy(excluded_members={"coder-2": RESERVED}, summoned=frozenset({"coder-2"}))


def bench(**kw):
    """Two seated-capable members and one the policy bars, which brings evidence."""
    return [
        FakeAgent("reasoner-1", "X"),
        CodingFake("coder-1", "X"),
        CodingFake("coder-2", "X", evidence=["the suite passes on both branches"], **kw),
    ]


def committee(tmp_path, policy=POLICY, **kw):
    return Committee(bench(), root=tmp_path, policy=policy, **kw)


# --- the rule, without an engine ---------------------------------------------

def test_capability_does_not_confer_a_seat():
    """The barred agent is exactly as capable as the seated one. It still does not sit."""
    selection = select(PROFILES, QuestionType.ENGINEERING, policy=POLICY)

    assert selection.seated == ["coder-1"]
    assert selection.excluded["coder-2"] == RESERVED, "the record carries the reason"
    assert selection.witnesses == ["coder-2"]


def test_a_barred_agent_is_never_seated_to_make_up_the_numbers():
    """A shortfall must not overturn the policy — that would be the whole point of it."""
    profiles = {"reasoner-1": GENERAL, "coder-2": CODING}
    widening = CommitteePolicy(excluded_members={"coder-2": RESERVED}, allow_fallback=True)
    selection = select(profiles, QuestionType.ENGINEERING, policy=widening, quorum=2)

    assert "coder-2" not in selection.seated, "not even as a fallback member"
    assert selection.seated == ["reasoner-1"], "the franchise widened to who may actually sit"
    assert selection.fallback is True, "and said so"


def test_a_policy_that_bars_everyone_leaves_no_committee_rather_than_a_pretend_one():
    selection = select({"coder-2": CODING}, QuestionType.ENGINEERING, policy=POLICY)

    assert selection.seated == []
    assert selection.witnesses == ["coder-2"], "still able to give evidence"


def test_the_prime_minister_may_appoint_an_agent_policy_would_not_seat():
    """No exclusion is permanent, and none is a property of the agent."""
    appointed = POLICY.with_appointments(allow=["coder-2"])
    selection = select(PROFILES, QuestionType.ENGINEERING, policy=appointed)

    assert selection.seated == ["coder-1", "coder-2"]
    assert selection.appointed == ["coder-2"], "seated against standing policy, and recorded"
    assert selection.witnesses == [], "an appointed member is a member, not a witness"


def test_a_member_may_be_recused_for_one_case():
    """Conflict of interest: it may still give evidence, it just may not vote on it."""
    recused = CommitteePolicy().with_appointments(recuse={"coder-1": "authored the code under review"})
    selection = select(PROFILES, QuestionType.ENGINEERING, policy=recused)

    assert selection.seated == ["coder-2"]
    assert "authored" in selection.excluded["coder-1"]
    assert "coder-1" in selection.witnesses


def test_a_question_of_judgement_summons_no_witnesses():
    """Nothing is settled by running something, so no harness is summoned to run it."""
    selection = select(PROFILES, QuestionType.GENERAL_DELIBERATION, policy=POLICY)

    assert selection.seated == ["reasoner-1"]
    assert selection.witnesses == []


def test_policy_carries_resource_terms_without_claiming_to_enforce_them():
    """`token_budget` is a hook for a Treasury that does not exist yet, and says so."""
    policy = CommitteePolicy(limits=DeliberationLimits(max_rounds=1), token_budget=50_000)
    assert policy.summary()["token_budget"] == 50_000
    assert policy.summary()["token_budget_enforced"] is False
    assert policy.summary()["limits"]["max_rounds"] == 1


def test_a_policy_that_widens_the_franchise_has_to_say_so():
    """No suitably appointed Committee is an honest answer; a wrong room is not."""
    profiles = {"reasoner-1": GENERAL, "coder-1": CODING}
    refused = select(profiles, QuestionType.ENGINEERING, quorum=2)
    widened = select(profiles, QuestionType.ENGINEERING, quorum=2,
                     policy=CommitteePolicy(allow_fallback=True))

    assert refused.seated == ["coder-1"], "the right chamber, short-handed"
    assert refused.fallback is False
    assert "goes to the Prime Minister" in refused.note
    assert set(widened.seated) == {"coder-1", "reasoner-1"} and widened.fallback is True


# --- the engine ---------------------------------------------------------------

@pytest.mark.asyncio
async def test_a_witness_gives_evidence_and_takes_no_vote(tmp_path):
    """The Committee may summon the Civil Service. It acquires no seat by answering."""
    report = await committee(tmp_path, policy=SUMMONING).consider(
        "problem", question_type=QuestionType.ENGINEERING
    )

    assert report.committee.voting_members == ["coder-1"]
    assert report.committee.witnesses == ["coder-2"]
    assert [e.agent for e in report.evidence] == ["coder-2"], "its artifacts are on the record"
    assert "coder-2" not in report.recommendations, "and it holds no position"
    assert "coder-2" not in report.participating_agents
    assert "coder-2" not in (report.tally.majority_members + report.tally.dissenting_members)


@pytest.mark.asyncio
async def test_a_witness_does_not_count_towards_quorum(tmp_path):
    """Evidence is not attendance: a room of one with a witness is still a room of one."""
    roster = await committee(tmp_path).survey(QuestionType.ENGINEERING)

    assert roster.participating_members == ["coder-1"]
    assert roster.sole_member is True
    assert roster.attendance == "1/1", "the witness is not a seat, empty or otherwise"
    assert roster.executors == ["coder-2"], "it could carry the decision out, though"


@pytest.mark.asyncio
async def test_a_witness_that_is_absent_is_not_an_empty_seat(tmp_path):
    agents = [CodingFake("coder-1", "X"), UnavailableFake("coder-2", "X")]
    roster = await Committee(agents, root=tmp_path, policy=POLICY).survey(QuestionType.ENGINEERING)

    assert roster.witnesses == [], "nothing is owed to the Committee by an agent with no vote"
    assert roster.degraded is False
    assert roster.unavailable_members == []


@pytest.mark.asyncio
async def test_an_appointed_member_votes(tmp_path):
    report = await Committee(
        bench(), root=tmp_path, policy=POLICY.with_appointments(allow=["coder-2"])
    ).consider("problem", question_type=QuestionType.ENGINEERING)

    assert report.committee.voting_members == ["coder-1", "coder-2"]
    assert report.committee.appointed_members == ["coder-2"]
    assert "coder-2" in report.recommendations
    assert report.committee.witnesses == []


@pytest.mark.asyncio
async def test_the_case_record_says_who_sat_and_who_was_summoned(tmp_path):
    report = await committee(tmp_path).consider("problem", question_type=QuestionType.ENGINEERING)
    case = json.loads((case_path(tmp_path, report.case_id) / "case.json").read_text())

    assert case["agents"] == ["coder-1"]
    assert case["witnesses"] == ["coder-2"]
    assert case["policy"]["excluded_members"] == {"coder-2": RESERVED}
    assert case["policy"]["token_budget_enforced"] is False


@pytest.mark.asyncio
async def test_a_policy_may_hold_the_committee_to_fewer_rounds(tmp_path):
    """The Treasury may spend less than the caller asked for, never more."""
    thrifty = Committee(bench(), max_rounds=5, root=tmp_path,
                        policy=CommitteePolicy(limits=DeliberationLimits(max_rounds=2)))
    generous = Committee(bench(), max_rounds=2, root=tmp_path,
                         policy=CommitteePolicy(limits=DeliberationLimits(max_rounds=5)))

    assert thrifty.max_rounds == 2
    assert generous.max_rounds == 2


# --- what each agent is told --------------------------------------------------

def context_for(roster, identity, profile, appointment=Appointment.MEMBER):
    return CommitteeContext(
        case_id="C1", identity=identity, roster=roster, profile=profile, appointment=appointment
    )


@pytest.mark.asyncio
async def test_a_witness_is_told_it_has_no_vote(tmp_path):
    roster = await committee(tmp_path).survey(QuestionType.ENGINEERING)
    block = committee_context_block(context_for(roster, "coder-2", CODING, Appointment.WITNESS))

    assert "You are a witness before this Committee, not a member of it." in block
    assert "You hold no vote" in block
    assert "Your appointment for this case:\n- Witness" in block


@pytest.mark.asyncio
async def test_a_witness_is_told_that_explaining_its_own_work_is_the_point(tmp_path):
    """The most useful witness to an implementation is the agent that wrote it."""
    roster = await committee(tmp_path).survey(QuestionType.ENGINEERING)
    prompt = evidence_prompt(
        context_for(roster, "coder-2", CODING, Appointment.WITNESS), "the problem", {}
    )

    assert "Explaining your own work is what a witness is for. Defending it is not." in prompt


@pytest.mark.asyncio
async def test_a_member_is_told_who_it_may_summon(tmp_path):
    roster = await committee(tmp_path).survey(QuestionType.ENGINEERING)
    block = committee_context_block(context_for(roster, "coder-1", CODING))

    assert "Witnesses the Committee may summon (non-voting):" in block
    assert "coder-2" in block
    assert "You are one voting member of this Committee." in block


@pytest.mark.asyncio
async def test_an_implementation_note_names_its_witnesses_and_a_suggested_executor(tmp_path):
    """The Committee decides; the Civil Service is told who is expected to implement."""
    from avfd.notes import ratify_implementation_note, render_markdown
    from fakes import NoteFake

    agents = [
        NoteFake("reasoner-1", "Adopt X"),
        NoteFake("coder-1", "Adopt X"),
        CodingFake("coder-2", "Adopt X", evidence=["X builds clean"]),
    ]
    # coder-1 is a NoteFake, so it deliberates without an execution environment; the
    # barred coder-2 is the only agent that could author a patch.
    report = await Committee(agents, root=tmp_path, policy=POLICY).consider(
        "problem", question_type=QuestionType.MIXED
    )
    assert report.committee.witnesses == ["coder-2"]

    record = await ratify_implementation_note(agents, report.case_id, root=tmp_path)
    markdown = render_markdown(record)

    assert record.note.provenance.executors == ["coder-2"]
    assert record.note.provenance.witnesses == ["coder-2"]
    assert "**Suggested executor:** coder-2" in markdown
    assert "**Evidence from (non-voting):** coder-2" in markdown
    assert "not an instruction AVFD will carry out" in markdown
    assert "coder-2" not in record.note.provenance.participating_agents, "it never voted"


# --- execution is its own appointment -----------------------------------------

def roster_with(candidates, members, witnesses=()):
    from avfd.models import CommitteeRoster
    return CommitteeRoster(
        voting_members=list(members), participating_members=list(members),
        minimum_quorum=1, witnesses=list(witnesses), executor_candidates=list(candidates),
    )


def test_an_executor_need_not_have_testified():
    """Witness and executor are separate roles; neither implies the other."""
    roster = roster_with(candidates=["coder-2"], members=["reasoner-1"], witnesses=[])

    assert roster.executors == ["coder-2"], "it gave no evidence and is still fit to implement"
    assert roster.executor_conflict is False


def test_a_member_is_not_preferred_while_someone_else_could_do_it():
    """A member should not implement its own recommendation if there is an alternative."""
    roster = roster_with(candidates=["coder-1", "coder-2"], members=["coder-1"])

    assert roster.executors == ["coder-2"]
    assert roster.executor_conflict is False


def test_committee_service_does_not_disqualify_the_only_candidate():
    """Nor is it a permanent bar: the nomination stands, flagged for approval."""
    roster = roster_with(candidates=["coder-1"], members=["coder-1"])

    assert roster.executors == ["coder-1"], "not silently dropped"
    assert roster.executor_conflict is True, "and not silently nominated either"


def test_no_candidate_is_no_conflict():
    roster = roster_with(candidates=[], members=["reasoner-1"])
    assert roster.executors == [] and roster.executor_conflict is False


@pytest.mark.asyncio
async def test_an_appointed_member_is_not_automatically_the_executor(tmp_path):
    """Appointing the implementation agent to a seat does not hand it the work too."""
    agents = [CodingFake("coder-1", "X"), CodingFake("coder-2", "X")]
    committee = Committee(agents, root=tmp_path, policy=POLICY)

    ordinary = await committee.survey(QuestionType.ENGINEERING)
    assert ordinary.executors == ["coder-2"], "the witness, which took no part in the vote"
    assert ordinary.executor_conflict is False

    appointed = await Committee(
        agents, root=tmp_path, policy=POLICY.with_appointments(allow=["coder-2"])
    ).survey(QuestionType.ENGINEERING)
    assert appointed.voting_members == ["coder-1", "coder-2"]
    assert appointed.executor_conflict is True, "every candidate now voted; ask the Prime Minister"


@pytest.mark.asyncio
async def test_a_question_of_judgement_still_has_an_executor(tmp_path):
    """No witnesses are summoned, and the decision still has to be implemented."""
    roster = await committee(tmp_path).survey(QuestionType.GENERAL_DELIBERATION)

    assert roster.witnesses == []
    assert roster.executors == ["coder-1", "coder-2"], "present, capable, and not voting"


@pytest.mark.asyncio
async def test_a_conflicted_nomination_reaches_the_note_with_its_warning(tmp_path):
    from avfd.notes import ratify_implementation_note, render_markdown
    from fakes import NoteFake

    from avfd.agents.base import CODING_AGENT

    class CodingNoteFake(NoteFake):
        """A member that can run things and also ratify a note."""
        profile = CODING_AGENT

    agents = [NoteFake("reasoner-1", "Adopt X"), CodingNoteFake("coder-1", "Adopt X")]
    report = await Committee(agents, root=tmp_path).consider(
        "problem", question_type=QuestionType.MIXED
    )
    assert report.committee.executor_conflict is True

    record = await ratify_implementation_note(agents, report.case_id, root=tmp_path)
    markdown = render_markdown(record)

    assert record.note.provenance.executors == ["coder-1"]
    assert "the Prime Minister should approve" in markdown


def test_a_ceiling_of_zero_is_not_printed_as_no_ceiling():
    """`max_witness_calls=0` is the tightest limit there is, and was read as its absence."""
    from avfd.cli import render_limit

    assert render_limit(None) == "unbounded"
    assert render_limit(0) == "0", "no witness may be called — the opposite of unbounded"
    assert render_limit(2) == "2"
