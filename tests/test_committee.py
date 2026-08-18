"""Committee composition, institutional context, and the membership/participation split."""
import json

import pytest

from avfd.agents.prompting import (
    challenge_prompt,
    committee_context_block,
    note_review_prompt,
    proposal_prompt,
    revision_prompt,
)
from avfd.engine import Committee, QuorumError
from avfd.models import (
    Claim,
    CommitteeContext,
    CommitteeRole,
    CommitteeRoster,
    Position,
    TerminalStatus,
)
from fakes import FakeAgent, NonDeliberatingFake, NoteFake, UnavailableFake


def position(recommendation: str) -> Position:
    return Position(
        recommendation=recommendation,
        claims=[Claim(statement="a claim", reasoning="because", confidence=0.7)],
    )


def context(identity="claude", voting=("claude", "codex", "gemini"),
            participating=("claude", "codex"), unavailable=("gemini",),
            quorum=2, role=CommitteeRole.VOTING_MEMBER) -> CommitteeContext:
    return CommitteeContext(
        case_id="20260817T022122Z",
        identity=identity,
        role=role,
        roster=CommitteeRoster(
            voting_members=list(voting),
            participating_members=list(participating),
            unavailable_members=list(unavailable),
            minimum_quorum=quorum,
        ),
    )


# --- composition and quorum -------------------------------------------------

@pytest.mark.asyncio
async def test_all_configured_members_available(tmp_path):
    committee = Committee([FakeAgent("a", "X"), FakeAgent("b", "X"), FakeAgent("c", "X")], root=tmp_path)
    roster = await committee.survey()

    assert roster.voting_members == ["a", "b", "c"]
    assert roster.participating_members == ["a", "b", "c"]
    assert roster.unavailable_members == []
    assert roster.has_quorum


@pytest.mark.asyncio
async def test_optional_member_unavailable_but_quorum_holds(tmp_path):
    agents = [FakeAgent("a", "X"), FakeAgent("b", "X"), UnavailableFake("c", "X")]
    committee = Committee(agents, min_quorum=2, root=tmp_path)
    roster = await committee.survey()

    assert roster.voting_members == ["a", "b", "c"], "an absent member is still a member"
    assert roster.participating_members == ["a", "b"]
    assert roster.unavailable_members == ["c"]
    assert roster.has_quorum

    report = await committee.consider("problem", roster=roster)
    assert report.status is TerminalStatus.UNANIMOUS_RECOMMENDATION
    assert report.participating_agents == ["a", "b"], "the absent member must not vote"


@pytest.mark.asyncio
async def test_quorum_lost_when_too_many_are_unavailable(tmp_path):
    agents = [FakeAgent("a", "X"), UnavailableFake("b", "X"), UnavailableFake("c", "X")]
    committee = Committee(agents, min_quorum=2, root=tmp_path)
    roster = await committee.survey()

    assert not roster.has_quorum
    assert roster.unavailable_members == ["b", "c"]
    with pytest.raises(QuorumError):
        await committee.consider("problem", roster=roster)


@pytest.mark.asyncio
async def test_a_missing_member_does_not_crash_deliberation(tmp_path):
    """Requirement: a missing optional member must not crash deliberation."""
    committee = Committee([FakeAgent("a", "X"), FakeAgent("b", "X"), UnavailableFake("gone", "X")],
                          min_quorum=2, root=tmp_path)
    report = await committee.consider("problem")
    assert report.status is TerminalStatus.UNANIMOUS_RECOMMENDATION


@pytest.mark.asyncio
async def test_minimum_quorum_remains_configurable(tmp_path):
    agents = [FakeAgent("a", "X"), FakeAgent("b", "X")]
    assert (await Committee(agents, min_quorum=3, root=tmp_path).survey()).has_quorum is False
    assert (await Committee(agents, min_quorum=2, root=tmp_path).survey()).has_quorum is True


# --- attachment is not membership -------------------------------------------

@pytest.mark.asyncio
async def test_an_agent_that_cannot_deliberate_is_not_seated_or_counted(tmp_path):
    agents = [FakeAgent("a", "X"), FakeAgent("b", "X"), NonDeliberatingFake("adviser", "X")]
    committee = Committee(agents, min_quorum=2, root=tmp_path)
    roster = await committee.survey()

    assert "adviser" not in roster.voting_members
    assert "adviser" not in roster.participating_members
    assert "adviser" in roster.attached_members, "attached, and visibly so"
    assert "deliberation capability" in roster.excluded_members["adviser"]

    report = await committee.consider("problem", roster=roster)
    assert "adviser" not in report.participating_agents
    assert agents[2].contexts == [], "an agent without the capability is never invited to deliberate"


# --- the institutional context ----------------------------------------------

def test_context_block_states_identity_role_and_authority():
    block = committee_context_block(context(identity="claude"))
    assert "IDENTITY" not in block  # rendered as a labelled section, not a bare key
    assert "Your identity:\n- claude" in block
    assert f"Your role:\n- {CommitteeRole.VOTING_MEMBER}" in block
    assert "Authority:\n- Advisory only" in block


def test_context_block_distinguishes_membership_from_participation():
    block = committee_context_block(context())
    voting = block.split("Voting Committee:")[1].split("Your identity:")[0]
    participating = block.split("Participating:")[1].split("Unavailable:")[0]
    unavailable = block.split("Unavailable:")[1].split("Attendance:")[0]

    assert "gemini" in voting, "an unavailable member is still a voting member"
    assert "gemini" not in participating
    assert "gemini" in unavailable
    assert "Minimum quorum:\n- 2" in block


def test_context_block_carries_the_case_id():
    assert "Case: 20260817T022122Z" in committee_context_block(context())


def test_an_existing_member_is_recognizable_as_one():
    """A member reading its context can tell that a peer is already seated."""
    block = committee_context_block(context(identity="claude"))
    assert "codex" in block.split("Voting Committee:")[1].split("Your identity:")[0]
    assert "Do not propose an existing Committee member as a new candidate" in block


def test_the_role_is_not_assumed_to_be_voting():
    block = committee_context_block(context(role=CommitteeRole.NOTE_DRAFTER))
    assert str(CommitteeRole.NOTE_DRAFTER) in block


def test_the_protocol_names_no_provider():
    """Roster content comes from configuration; the rendered protocol text does not."""
    block = committee_context_block(
        context(identity="alpha", voting=("alpha", "beta"), participating=("alpha", "beta"), unavailable=())
    )
    for provider in ("claude", "codex", "gemini"):
        assert provider not in block.lower()


# --- what each phase may see ------------------------------------------------

def test_proposal_prompt_knows_identities_but_holds_no_positions():
    prompt = proposal_prompt(context(identity="claude"), "the problem")

    assert "codex" in prompt, "identities are shared context"
    assert "Form your initial position independently" in prompt
    assert "their current positions have not been provided" in prompt
    assert "OTHER COMMITTEE POSITIONS" not in prompt
    # The response schema legitimately mentions "recommendation"; what must never
    # appear is another member's actual content.
    for leak in ("Adopt X", "Adopt Y", "a claim", "because"):
        assert leak not in prompt


def test_proposal_prompt_leaks_nothing_even_when_positions_exist():
    """The proposal builder takes no positions argument at all — the leak is impossible."""
    import inspect
    assert "positions" not in inspect.signature(proposal_prompt).parameters


def test_challenge_prompt_attributes_each_position_to_its_member():
    positions = {"claude": position("Adopt X"), "codex": position("Adopt Y"), "gemini": position("Adopt Z")}
    prompt = challenge_prompt(context(identity="claude"), "the problem", positions)

    assert "OTHER COMMITTEE POSITIONS" in prompt
    body = prompt.split("OTHER COMMITTEE POSITIONS")[1]
    assert "codex:" in body and "Adopt Y" in body
    assert "gemini:" in body and "Adopt Z" in body
    assert "Adopt X" not in body, "a member is not shown its own position as another's"
    assert "Do not challenge their membership or authority" in prompt


def test_revision_prompt_preserves_membership_context():
    prompt = revision_prompt(context(identity="claude"), "the problem", position("Adopt X"), [])

    assert "COMMITTEE CONTEXT" in prompt
    assert "You remain a voting Committee member." in prompt
    assert "You may change your position" in prompt
    assert "Adopting another member's stronger argument is legitimate." in prompt
    assert "not required to defend your original proposal" in prompt
    assert "Unresolved disagreement is preferable to artificial consensus." in prompt


def test_every_phase_carries_the_context_block():
    ctx = context()
    positions = {"claude": position("Adopt X"), "codex": position("Adopt Y")}
    for prompt in (
        proposal_prompt(ctx, "p"),
        challenge_prompt(ctx, "p", positions),
        revision_prompt(ctx, "p", position("Adopt X"), []),
    ):
        assert prompt.startswith("COMMITTEE CONTEXT")


# --- the context actually reaches the agents --------------------------------

@pytest.mark.asyncio
async def test_each_member_receives_its_own_identity(tmp_path):
    agents = [FakeAgent("a", "X"), FakeAgent("b", "X"), UnavailableFake("c", "X")]
    await Committee(agents, min_quorum=2, root=tmp_path).consider("problem")

    for agent in agents[:2]:
        assert agent.contexts, "every participating member is given context"
        assert {c.identity for c in agent.contexts} == {agent.name}
        roster = agent.contexts[0].roster
        assert roster.voting_members == ["a", "b", "c"]
        assert roster.unavailable_members == ["c"]


@pytest.mark.asyncio
async def test_note_invocations_carry_context_and_name_the_role(tmp_path):
    from avfd.notes import ratify_implementation_note

    case_dir = tmp_path / ".avfd" / "cases" / "20260101T000000Z"
    case_dir.mkdir(parents=True)
    (case_dir / "report.json").write_text(json.dumps({
        "case_id": "20260101T000000Z", "problem": "problem",
        "status": "UNANIMOUS_RECOMMENDATION", "rounds": 1,
        "participating_agents": ["a", "b"],
        "recommendations": {"a": "Adopt X", "b": "Adopt X"},
        "rationale": "agreed",
        "committee": {
            "voting_members": ["a", "b", "c"], "participating_members": ["a", "b"],
            "unavailable_members": ["c"], "minimum_quorum": 2,
        },
    }), encoding="utf-8")

    agents = [NoteFake("a"), NoteFake("b")]
    await ratify_implementation_note(agents, "20260101T000000Z", root=tmp_path)

    drafter_roles = [c.role for c in agents[0].note_contexts]
    assert CommitteeRole.NOTE_DRAFTER in drafter_roles, "drafting is a distinct role"
    assert all(c.roster.voting_members == ["a", "b", "c"] for c in agents[0].note_contexts)
    assert [c.role for c in agents[1].note_contexts] == [CommitteeRole.VOTING_MEMBER]

    prompt = note_review_prompt(context(), "problem", agents[0].reviewed_notes[0])
    assert prompt.startswith("COMMITTEE CONTEXT")


# --- persistence ------------------------------------------------------------

@pytest.mark.asyncio
async def test_membership_survives_case_persistence(tmp_path):
    agents = [FakeAgent("a", "X"), FakeAgent("b", "X"), UnavailableFake("c", "X")]
    report = await Committee(agents, min_quorum=2, root=tmp_path).consider("problem")
    case_dir = tmp_path / ".avfd" / "cases" / report.case_id

    saved_case = json.loads((case_dir / "case.json").read_text())["committee"]
    assert saved_case["voting_members"] == ["a", "b", "c"]
    assert saved_case["participating_members"] == ["a", "b"]
    assert saved_case["unavailable_members"] == ["c"]
    assert saved_case["minimum_quorum"] == 2
    assert saved_case["attendance"] == "2/3", "attendance is recorded, not recomputed by readers"
    assert saved_case["degraded"] is True

    saved_report = json.loads((case_dir / "report.json").read_text())["committee"]
    assert saved_report == saved_case, "the report carries the same roster as the case"


@pytest.mark.asyncio
async def test_roster_round_trips_through_the_report_model(tmp_path):
    from avfd.notes import load_report, roster_for

    agents = [FakeAgent("a", "X"), FakeAgent("b", "X"), UnavailableFake("c", "X")]
    report = await Committee(agents, min_quorum=2, root=tmp_path).consider("problem")

    reloaded = load_report(tmp_path, report.case_id)
    assert reloaded.committee == report.committee
    assert roster_for(reloaded).unavailable_members == ["c"]


def test_a_report_without_a_roster_still_yields_one(tmp_path):
    """Reports written before rosters existed remain readable."""
    from avfd.models import FinalReport
    from avfd.notes import roster_for

    legacy = FinalReport(
        case_id="20260101T000000Z", problem="p", status=TerminalStatus.UNANIMOUS_RECOMMENDATION,
        rounds=1, participating_agents=["a", "b"],
        recommendations={"a": "X", "b": "X"}, rationale="r",
    )
    assert legacy.committee is None
    roster = roster_for(legacy)
    assert roster.voting_members == ["a", "b"]
    assert roster.participating_members == ["a", "b"]
    assert roster.unavailable_members == []
