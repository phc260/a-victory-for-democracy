"""Commissioning: the invariants that make the machinery safe to run for real.

Each test here corresponds to a check performed before the first live sitting. They
are deliberately blunt — a phantom vote, a witness invoked without being called, a
fourth round, two cases sharing an audit trail — because each one is a failure a
reader of the record could not detect afterwards.
"""
import asyncio
import json

import pytest

from avfd.appointment import CommitteePolicy, DeliberationLimits
from avfd.engine import Committee
from avfd.models import Disposition, Position, QuestionType, TerminalStatus
from avfd.motions import MotionRegister
from avfd.storage import CaseExists, CaseStore, case_path, make_case_id
from fakes import CodingFake, FakeAgent

SUMMONED = CommitteePolicy(
    excluded_members={"coder-2": "reserved for implementation work"},
    summoned=frozenset({"coder-2"}),
)
RESERVED = CommitteePolicy(excluded_members={"coder-2": "reserved for implementation work"})


# --- B. an engineering sitting spends nobody it did not call ------------------

@pytest.mark.asyncio
async def test_an_available_witness_is_never_invoked_unless_summoned(tmp_path):
    witness = CodingFake("coder-2", "X", evidence=["the suite passes"])
    agents = [CodingFake("coder-1", "X"), witness]

    report = await Committee(agents, root=tmp_path, policy=RESERVED).consider(
        "problem", question_type=QuestionType.ENGINEERING
    )

    assert report.committee.witnesses == ["coder-2"], "available"
    assert report.committee.summoned_witnesses == [], "and not called"
    assert witness.investigations == [], "so not invoked, and costing nothing"
    assert report.evidence == []


@pytest.mark.asyncio
async def test_a_summoned_witness_attends_and_still_holds_no_vote(tmp_path):
    witness = CodingFake("coder-2", "X", evidence=["patch A fixes it; patch B does not"])
    agents = [CodingFake("coder-1", "X"), witness]

    report = await Committee(agents, root=tmp_path, policy=SUMMONED).consider(
        "problem", question_type=QuestionType.ENGINEERING
    )

    assert witness.investigations, "called, and therefore invoked"
    assert [e.agent for e in report.evidence] == ["coder-2"]
    assert "coder-2" not in report.recommendations
    assert "coder-2" not in report.participating_agents


@pytest.mark.asyncio
async def test_the_committee_may_call_a_witness_mid_proceeding(tmp_path):
    """A summons from the Committee is a request the engine checks, not an instruction."""
    class Calling(FakeAgent):
        profile = CodingFake.profile

        def __init__(self, name, recommendation, calls):
            super().__init__(name, recommendation, ready=False)
            self.calls = calls

        async def assess(self, context, problem, revisions):
            assessment = await super().assess(context, problem, revisions)
            return assessment.model_copy(update={"summon": self.calls})

    witness = CodingFake("coder-2", "X", evidence=["measured on the corpus"])
    # One real name, one invented: a member must not be able to spend the context of
    # an agent that is not attached by naming it.
    agents = [Calling("coder-1", "X", ["coder-2", "phantom"]), witness]

    report = await Committee(agents, root=tmp_path, policy=RESERVED, max_rounds=2).consider(
        "problem", question_type=QuestionType.ENGINEERING
    )

    assert report.committee.summoned_witnesses == ["coder-2"]
    assert "phantom" not in report.committee.summoned_witnesses
    assert [e.agent for e in report.evidence] == ["coder-2"]
    summons = [e for e in report.membership_events if e.event == "summoned"]
    assert summons and summons[0].reason == "summoned by coder-1"


@pytest.mark.asyncio
async def test_witness_calls_can_be_capped_by_policy(tmp_path):
    class Calling(FakeAgent):
        async def assess(self, context, problem, revisions):
            assessment = await super().assess(context, problem, revisions)
            return assessment.model_copy(update={"summon": ["coder-2"], "ready_to_conclude": False})

    policy = CommitteePolicy(
        excluded_members={"coder-2": "reserved"},
        limits=DeliberationLimits(max_rounds=2, max_witness_calls=0),
    )
    agents = [CodingFake("coder-1", "X"), CodingFake("coder-2", "X", evidence=["ran it"])]

    report = await Committee(agents, root=tmp_path, policy=policy).consider(
        "problem", question_type=QuestionType.ENGINEERING
    )

    assert report.committee.summoned_witnesses == [], "the ceiling held"


# --- D. a member that leaves takes its vote with it ---------------------------

class Deserter(FakeAgent):
    """Revises successfully, then fails in the phase after."""

    def __init__(self, name, recommendation, *, fail_in="assess"):
        super().__init__(name, recommendation)
        self.fail_in = fail_in
        self.revised = False

    async def revise(self, context, problem, own, challenges):
        self.revised = True
        return await super().revise(context, problem, own, challenges)

    async def assess(self, context, problem, revisions):
        if self.fail_in == "assess":
            raise RuntimeError("adapter died after revising")
        return await super().assess(context, problem, revisions)


@pytest.mark.asyncio
async def test_a_member_that_fails_after_revising_casts_no_vote(tmp_path):
    """Its revision was real. Its membership was not, by the time the votes were counted."""
    deserter = Deserter("c", "Adopt Y")
    agents = [FakeAgent("a", "Adopt X"), FakeAgent("b", "Adopt X"), deserter]

    report = await Committee(agents, root=tmp_path).consider("problem")

    assert deserter.revised, "it really did revise before it died"
    assert report.participating_agents == ["a", "b"]
    assert set(report.recommendations) == {"a", "b"}
    assert "c" not in report.tally.majority_members
    assert "c" not in report.tally.dissenting_members
    assert "c" not in report.tally.dissenting_recommendations
    assert report.status is TerminalStatus.UNANIMOUS_RECOMMENDATION, "a and b agreed; c is gone"


@pytest.mark.asyncio
async def test_the_final_recommendations_are_exactly_the_final_committee(tmp_path):
    """The invariant, stated as a test: no vote without a seat, no seat without a vote."""
    agents = [FakeAgent("a", "X"), FakeAgent("b", "X"), Deserter("c", "Y")]
    report = await Committee(agents, root=tmp_path).consider("problem")

    assert set(report.recommendations) == set(report.committee.participating_members)
    assert set(report.recommendations) == set(report.participating_agents)


@pytest.mark.asyncio
async def test_a_departure_stays_in_the_audit_record(tmp_path):
    """The Committee shrank. The record must not read as though it never held three."""
    agents = [FakeAgent("a", "X"), FakeAgent("b", "X"), Deserter("c", "Y")]
    report = await Committee(agents, root=tmp_path).consider("problem")

    assert report.initial_committee.participating_members == ["a", "b", "c"]
    assert report.committee.participating_members == ["a", "b"]
    withdrawn = [e for e in report.membership_events if e.event == "withdrawn"]
    assert [e.member for e in withdrawn] == ["c"]
    assert withdrawn[0].phase == "assessment" and "adapter died" in withdrawn[0].reason


# --- E. members vote on motions, not on prose ---------------------------------

class Mover(FakeAgent):
    """Moves a motion in its own words, and can support one by identifier later."""

    def __init__(self, name, motion, recommendation, *, support=""):
        super().__init__(name, recommendation)
        self.motion_text = motion
        self.support = support

    async def propose(self, context, problem):
        position = await super().propose(context, problem)
        return position.model_copy(update={"motion": self.motion_text})

    async def revise(self, context, problem, own, challenges):
        revision = await super().revise(context, problem, own, challenges)
        if self.support:
            return revision.model_copy(update={"motion_id": self.support})
        return revision.model_copy(update={"motion": self.motion_text})


@pytest.mark.asyncio
async def test_two_members_supporting_one_motion_are_one_bloc(tmp_path):
    """Prose differs; the vote does not."""
    agents = [
        Mover("a", "Adopt generic marker-class validation", "Use generic marker-class validation."),
        Mover("b", "", "Adopt Implementation B with class-generic root validation.", support="M1"),
    ]

    report = await Committee(agents, root=tmp_path).consider("problem")

    assert report.tally.unanimous is True
    assert report.tally.majority_members == ["a", "b"]
    assert report.tally.majority_motion == "M1"
    assert report.recommendations["a"] != report.recommendations["b"], "reasoning kept apart"
    assert report.status is TerminalStatus.UNANIMOUS_RECOMMENDATION


def test_motion_identity_is_textual_and_deterministic():
    """No model is asked whether two motions mean the same thing."""
    register = MotionRegister()
    first = register.move("Adopt generic marker-class validation", member="a")
    same = register.move("  adopt Generic marker-class validation.  ", member="b")
    other = register.move("Adopt implementation A", member="c")

    assert same.id == first.id and same.moved_by == ["a", "b"]
    assert other.id != first.id and len(register) == 2


@pytest.mark.asyncio
async def test_an_abstention_carries_no_motion(tmp_path):
    class Abstainer(FakeAgent):
        async def revise(self, context, problem, own, challenges):
            revision = await super().revise(context, problem, own, challenges)
            return revision.model_copy(update={
                "position": own.model_copy(update={"disposition": Disposition.ABSTAIN}),
            })

    agents = [FakeAgent("a", "Adopt X"), FakeAgent("b", "Adopt X"), Abstainer("c", "Adopt Y")]
    report = await Committee(agents, root=tmp_path).consider("problem")

    assert report.tally.abstaining_members == ["c"]
    assert "c" not in report.tally.majority_members + report.tally.dissenting_members
    assert report.tally.unanimous is True, "unanimous among those who voted"


# --- F. the round ceiling is the engine's, not the members' -------------------

class NeverConcludes(FakeAgent):
    """Insists on another round, every round, for ever."""

    def __init__(self, name, recommendation):
        super().__init__(name, recommendation, ready=False)
        self.rounds_seen = []

    async def assess(self, context, problem, revisions):
        self.rounds_seen.append(context.round)
        assessment = await super().assess(context, problem, revisions)
        return assessment.model_copy(update={
            "ready_to_conclude": False,
            "rationale": "Further deliberation is required.",
        })


@pytest.mark.asyncio
async def test_no_fourth_round_however_insistent_the_members(tmp_path):
    agents = [NeverConcludes("a", "Adopt X"), NeverConcludes("b", "Adopt Y")]

    report = await Committee(agents, max_rounds=3, root=tmp_path).consider("problem")

    assert [a.rounds_seen for a in agents] == [[1, 2, 3], [1, 2, 3]]
    assert report.rounds == 3
    assert report.terminated_at_limit is True
    assert not (case_path(tmp_path, report.case_id) / "round-04").exists()


@pytest.mark.asyncio
async def test_an_unresolved_proceeding_at_the_limit_goes_to_the_prime_minister(tmp_path):
    agents = [NeverConcludes("a", "Adopt X"), NeverConcludes("b", "Adopt Y")]

    report = await Committee(agents, max_rounds=3, root=tmp_path).consider("problem")

    assert report.status is TerminalStatus.REFERRED_TO_PRIME_MINISTER
    assert report.tally.majority_members == [], "nothing carried, so nothing is reported as carried"
    assert set(report.recommendations) == {"a", "b"}, "the positions survive the referral"


@pytest.mark.asyncio
async def test_unresolved_questions_survive_a_forced_ending(tmp_path):
    from fakes import FramingFake

    class Insistent(FramingFake):
        async def assess(self, context, problem, revisions):
            assessment = await super().assess(context, problem, revisions)
            return assessment.model_copy(update={"ready_to_conclude": False})

    agents = [
        Insistent("a", "Adopt X", questions=["does the parser handle the corpus"]),
        Insistent("b", "Adopt Y"),
    ]
    report = await Committee(agents, max_rounds=2, root=tmp_path).consider("problem")

    assert report.terminated_at_limit is True
    assert [q.question for q in report.unresolved_questions] == ["does the parser handle the corpus"]
    assert all(str(q.status) == "unresolved" for q in report.unresolved_questions)


@pytest.mark.asyncio
async def test_a_policy_ceiling_cannot_be_raised_by_the_caller(tmp_path):
    agents = [NeverConcludes("a", "X"), NeverConcludes("b", "Y")]
    committee = Committee(
        agents, max_rounds=10, root=tmp_path,
        policy=CommitteePolicy(limits=DeliberationLimits(max_rounds=2)),
    )

    report = await committee.consider("problem")
    assert report.rounds == 2 and committee.max_rounds == 2


# --- G. two proceedings, two records ------------------------------------------

def test_case_ids_do_not_collide_within_a_second():
    ids = {make_case_id() for _ in range(200)}
    assert len(ids) == 200
    assert all(len(case_id.split("-")) == 2 for case_id in ids)


def test_a_new_case_never_opens_over_an_existing_record(tmp_path):
    CaseStore(tmp_path, "20260818T054822Z-a81f42c7", new=True)
    with pytest.raises(CaseExists):
        CaseStore(tmp_path, "20260818T054822Z-a81f42c7", new=True)


@pytest.mark.asyncio
async def test_two_simultaneous_proceedings_keep_separate_records(tmp_path):
    first, second = await asyncio.gather(
        Committee([FakeAgent("a", "X"), FakeAgent("b", "X")], root=tmp_path).consider("first"),
        Committee([FakeAgent("a", "Y"), FakeAgent("b", "Y")], root=tmp_path).consider("second"),
    )

    assert first.case_id != second.case_id
    problems = {
        json.loads((case_path(tmp_path, r.case_id) / "case.json").read_text())["problem"]
        for r in (first, second)
    }
    assert problems == {"first", "second"}


# --- the sealed box knows who it is waiting for -------------------------------

@pytest.mark.asyncio
async def test_the_opening_record_is_verified_on_disk_not_only_in_memory(tmp_path):
    """An integrity check that reads only memory attests to the copy nobody audits."""
    from avfd.sealing import SealedProposals

    agents = [FakeAgent("a", "X"), FakeAgent("b", "X")]
    report = await Committee(agents, root=tmp_path).consider("problem")
    path = case_path(tmp_path, report.case_id) / "opening-positions.json"
    assert report.opening_intact is True

    # Rebuild the box exactly as the case sealed it: same positions, same digests.
    box = SealedProposals(expected=["a", "b"])
    for name, position in report.opening_positions.items():
        box.seal(name, position)
    box.commit()
    assert box.intact(path) is True, "an untouched record verifies"

    # Now edit the file under its digest, exactly as a later hand might.
    entries = json.loads(path.read_text())
    entries[0]["position"]["recommendation"] = "Adopt something else entirely"
    path.write_text(json.dumps(entries, indent=2))

    assert box.intact() is True, "memory is unchanged, and would have said nothing"
    assert box.intact(path) is False, "the copy that will be audited is the one that counts"


def test_the_box_will_not_close_over_a_missing_opening():
    from avfd.sealing import SealBroken, SealedProposals

    box = SealedProposals(expected=["a", "b"])
    box.seal("a", Position(recommendation="X"))

    with pytest.raises(SealBroken):
        box.commit()
    box.commit(present=["a"])  # b withdrew during the opening phase
    assert box.absent == ["b"]
