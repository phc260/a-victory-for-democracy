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
from avfd.engine import Committee, QuorumError, describe_failure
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
        if self.fail_in == "revise":
            raise ValueError("Agent did not return valid JSON")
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


# --- G. a sitting that collapses still explains itself ------------------------
#
# The failure this section was written from: a two-member engineering committee got
# as far as `round-01/challenges.json`, then stopped with "Committee quorum lost
# during deliberation (codex failed): 1/2 remaining". Everything an operator needed
# — which phase, which exception, what it said — was in hand at the moment the
# QuorumError was raised, and was thrown away with it. Nothing on disk recorded that
# a member had left at all.

def membership_of(root, case_id) -> dict:
    """The membership record as an operator finds it after an interrupted sitting."""
    return json.loads((case_path(root, case_id) / "membership.json").read_text())


@pytest.mark.asyncio
async def test_a_revision_failure_costs_a_seat_without_ending_the_sitting(tmp_path):
    """Quorum survives, so the Committee does. The member that failed does not vote."""
    deserter = Deserter("c", "Adopt Y", fail_in="revise")
    agents = [FakeAgent("a", "Adopt X"), FakeAgent("b", "Adopt X"), deserter]

    report = await Committee(agents, root=tmp_path).consider("problem")

    assert deserter.revised is False, "it never got a revision out"
    assert "c" in report.opening_positions, "but it did open, and that stands"
    assert set(report.recommendations) == {"a", "b"}, "an opening is not a vote"
    assert "c" not in report.tally.majority_members
    assert "c" not in report.tally.dissenting_members

    withdrawn = [e for e in report.membership_events if e.event == "withdrawn"]
    assert [(e.member, e.round, e.phase) for e in withdrawn] == [("c", 1, "revision")]
    assert withdrawn[0].reason == "ValueError: Agent did not return valid JSON"


@pytest.mark.asyncio
async def test_a_revision_failure_that_costs_quorum_names_what_actually_failed(tmp_path):
    """The reproduction, in miniature: two members, quorum two, one dies revising.

    The exception type and message are the whole diagnosis — a timeout, a non-zero
    exit and an unparseable reply are three different bugs and read identically once
    the adapter's own words are dropped.
    """
    agents = [FakeAgent("claude", "Adopt X"), Deserter("codex", "Adopt Y", fail_in="revise")]

    with pytest.raises(QuorumError) as caught:
        await Committee(agents, root=tmp_path, min_quorum=2).consider("problem")

    message = str(caught.value)
    assert "codex failed during revision" in message
    assert "ValueError: Agent did not return valid JSON" in message
    assert "1/2 remaining" in message


@pytest.mark.asyncio
async def test_a_collapsed_sitting_leaves_the_withdrawal_on_disk(tmp_path):
    """`_finish` is never reached, so the record cannot wait for it."""
    agents = [FakeAgent("claude", "Adopt X"), Deserter("codex", "Adopt Y", fail_in="revise")]

    with pytest.raises(QuorumError) as caught:
        await Committee(agents, root=tmp_path, min_quorum=2).consider("problem")

    case_id = caught.value.case_id
    assert case_id, "the operator is told which case to read"
    assert caught.value.case_path == case_path(tmp_path, case_id)

    record = membership_of(tmp_path, case_id)
    withdrawn = [e for e in record["events"] if e["event"] == "withdrawn"]
    assert [e["member"] for e in withdrawn] == ["codex"]
    assert withdrawn[0]["round"] == 1
    assert withdrawn[0]["phase"] == "revision"
    assert withdrawn[0]["reason"] == "ValueError: Agent did not return valid JSON"
    assert withdrawn[0]["at"], "and when"

    assert not (case_path(tmp_path, case_id) / "report.json").exists(), "no report was reached"


@pytest.mark.asyncio
async def test_an_interrupted_case_does_not_read_as_a_full_committee(tmp_path):
    """`case.json` is the Committee as convened. Something has to say what it became."""
    agents = [FakeAgent("claude", "Adopt X"), Deserter("codex", "Adopt Y", fail_in="revise")]

    with pytest.raises(QuorumError) as caught:
        await Committee(agents, root=tmp_path, min_quorum=2).consider("problem")

    convened = json.loads((case_path(tmp_path, caught.value.case_id) / "case.json").read_text())
    assert convened["committee"]["participating_members"] == ["claude", "codex"], "history, unedited"

    now = membership_of(tmp_path, caught.value.case_id)["roster"]
    assert now["participating_members"] == ["claude"]
    assert "codex" in now["unavailable_members"]


@pytest.mark.asyncio
async def test_the_membership_record_is_written_before_anyone_is_asked_anything(tmp_path):
    """A sitting that dies in the opening phase is still a sitting that convened."""
    class DeadOnArrival(FakeAgent):
        async def propose(self, context, problem):
            raise RuntimeError("codex exited 1: stream error")

    agents = [FakeAgent("claude", "Adopt X"), DeadOnArrival("codex", "Adopt Y")]

    with pytest.raises(QuorumError) as caught:
        await Committee(agents, root=tmp_path, min_quorum=2).consider("problem")

    record = membership_of(tmp_path, caught.value.case_id)
    assert [(e["member"], e["event"]) for e in record["events"]] == [
        ("claude", "seated"), ("codex", "seated"), ("codex", "withdrawn"),
    ]
    assert record["events"][-1]["phase"] == "opening" and record["events"][-1]["round"] == 0


@pytest.mark.asyncio
async def test_a_successful_sitting_leaves_the_same_record(tmp_path):
    """The journal is not a failure path bolted on; it is the membership record."""
    report = await Committee([FakeAgent("a", "X"), FakeAgent("b", "X")], root=tmp_path).consider("problem")

    record = membership_of(tmp_path, report.case_id)
    assert record["case_id"] == report.case_id
    assert record["roster"]["participating_members"] == ["a", "b"]
    assert [(e["member"], e["event"]) for e in record["events"]] == [("a", "seated"), ("b", "seated")]


def test_a_provider_that_answers_with_an_essay_does_not_become_the_diagnostic():
    """Truncated, flattened, and marked as truncated — never silently cut."""
    blob = RuntimeError("codex exited 1: " + "provider prose. " * 500)
    described = describe_failure(blob, limit=200)

    assert described.startswith("RuntimeError: codex exited 1: provider prose.")
    # The cap is on the provider's text; the exception type is ours and always kept.
    assert len(described) - len("RuntimeError: ") <= 201, "the cap holds"
    assert described.endswith("…"), "and says it was cut"

    multiline = describe_failure(ValueError("first line\n  second line"))
    assert multiline == "ValueError: first line second line", "one line, for one terminal line"
    assert describe_failure(RuntimeError()) == "RuntimeError", "no trailing colon over nothing"


@pytest.mark.asyncio
async def test_a_command_that_never_answers_is_killed_and_named():
    """The failure the Les Cloches sitting actually hit, at the level it happens.

    `codex exec` on a round-one revision prompt did not answer within the ceiling —
    reproduced from the case record at 600s, and again at 1200s from the repository
    the sitting was about. What matters for the record is that the ceiling raises
    something an operator can read, and does not leave the process behind.
    """
    from avfd.agents.cli_common import run_command

    with pytest.raises(RuntimeError) as caught:
        await run_command(["python3", "-c", "import time; time.sleep(30)"], timeout=0.2)

    assert str(caught.value) == "Command timed out: python3"
    assert describe_failure(caught.value) == "RuntimeError: Command timed out: python3"


@pytest.mark.asyncio
async def test_the_ceiling_a_member_hits_reaches_the_record_intact(tmp_path):
    """End to end, with the exact text `run_command` raises."""
    class Silent(FakeAgent):
        async def revise(self, context, problem, own, challenges):
            raise RuntimeError("Command timed out: codex")

    agents = [FakeAgent("claude", "Adopt X"), Silent("codex", "Adopt Y")]

    with pytest.raises(QuorumError) as caught:
        await Committee(agents, root=tmp_path, min_quorum=2).consider("problem")

    assert "codex failed during revision: RuntimeError: Command timed out: codex" in str(caught.value)
    withdrawn = [e for e in membership_of(tmp_path, caught.value.case_id)["events"] if e["event"] == "withdrawn"]
    assert withdrawn[0]["reason"] == "RuntimeError: Command timed out: codex"
    assert withdrawn[0]["round"] == 1 and withdrawn[0]["phase"] == "revision"
