"""Blind opening positions.

    No committee member may see another member's initial position before committing
    its own.

An invariant, not a convention: the ballot box refuses to be read early, and the
engine's opening phase has nothing to leak. Openings are then kept verbatim, so a
later change of mind can be read against the reasoning it replaced.
"""
import json

import pytest

from avfd.engine import Committee
from avfd.models import Claim, Position, QuestionType, TerminalStatus
from avfd.sealing import SealBroken, SealedProposals, digest_of
from fakes import FakeAgent, UnavailableFake


def position(recommendation: str, confidence: float = 0.8) -> Position:
    return Position(
        recommendation=recommendation,
        claims=[Claim(statement="s", reasoning="r", confidence=confidence)],
    )


# --- the box itself ----------------------------------------------------------

def test_nothing_can_be_read_out_before_the_box_is_closed():
    box = SealedProposals()
    box.seal("a", position("Adopt X"))

    with pytest.raises(SealBroken):
        box.reveal()
    with pytest.raises(SealBroken):
        box.opening("a")
    with pytest.raises(SealBroken):
        box.record()


def test_everything_can_be_read_once_it_is():
    box = SealedProposals()
    box.seal("a", position("Adopt X"))
    box.seal("b", position("Adopt Y"))
    box.commit()

    assert box.reveal() == {"a": position("Adopt X"), "b": position("Adopt Y")}
    assert box.opening("a").recommendation == "Adopt X"
    assert box.opening("nobody") is None


def test_a_member_cannot_submit_twice_or_submit_late():
    box = SealedProposals()
    box.seal("a", position("Adopt X"))
    with pytest.raises(SealBroken):
        box.seal("a", position("Adopt Y"))

    box.commit()
    with pytest.raises(SealBroken):
        box.seal("b", position("Adopt Z"))


def test_revealed_positions_are_copies():
    """Reading the openings must not be a way to edit them."""
    box = SealedProposals()
    box.seal("a", position("Adopt X"))
    box.commit()

    revealed = box.reveal()
    revealed["a"].recommendation = "Adopt something else"
    assert box.opening("a").recommendation == "Adopt X"
    assert box.intact()


def test_a_tampered_opening_is_detectable():
    box = SealedProposals()
    entry = box.seal("a", position("Adopt X"))
    box.commit()
    assert box.intact()

    entry.position.recommendation = "Adopt Y"
    assert not box.intact(), "the digest no longer matches what it sealed"


def test_the_digest_depends_only_on_content():
    assert digest_of(position("Adopt X")) == digest_of(position("Adopt X"))
    assert digest_of(position("Adopt X")) != digest_of(position("Adopt Y"))


# --- through the engine ------------------------------------------------------

@pytest.mark.asyncio
async def test_the_opening_phase_has_no_positions_to_leak(tmp_path):
    """Structural, not textual: the proposal call is given nothing to converge on."""
    import inspect

    from avfd.agents.base import Agent

    assert "positions" not in inspect.signature(Agent.propose).parameters

    agents = [FakeAgent("a", "X"), FakeAgent("b", "Y")]
    await Committee(agents, min_quorum=2, root=tmp_path).consider("problem")

    opening_context = agents[0].contexts[0]
    assert opening_context.round == 0
    assert opening_context.evidence == []
    assert opening_context.disputed_questions == [], (
        "disagreement cannot be named before anyone has committed a position"
    )


@pytest.mark.asyncio
async def test_the_openings_are_persisted_with_their_digests(tmp_path):
    agents = [FakeAgent("a", "Adopt X"), FakeAgent("b", "Adopt Y")]
    report = await Committee(agents, min_quorum=2, max_rounds=1, root=tmp_path).consider("problem")

    sealed = json.loads(
        (tmp_path / ".avfd" / "cases" / report.case_id / "opening-positions.json").read_text()
    )
    assert [entry["agent"] for entry in sealed] == ["a", "b"]
    assert all(len(entry["digest"]) == 64 for entry in sealed)
    assert all(entry["sealed_at"] for entry in sealed)
    assert {entry["position"]["recommendation"] for entry in sealed} == {"Adopt X", "Adopt Y"}


@pytest.mark.asyncio
async def test_the_report_keeps_the_openings_verbatim(tmp_path):
    """A later position must be readable against the one it replaced."""
    class Turncoat(FakeAgent):
        async def revise(self, context, problem, own, challenges):
            revision = await super().revise(context, problem, own, challenges)
            return revision.model_copy(update={
                "position": own.model_copy(update={"recommendation": "Adopt Y"}),
                "change_reason": "the benchmark settled it",
            })

    agents = [Turncoat("a", "Adopt X"), FakeAgent("b", "Adopt Y")]
    report = await Committee(agents, min_quorum=2, root=tmp_path).consider("problem")

    assert report.opening_positions["a"].recommendation == "Adopt X"
    assert report.recommendations["a"] == "Adopt Y"
    assert report.opening_intact is True
    assert report.status is TerminalStatus.UNANIMOUS_RECOMMENDATION


@pytest.mark.asyncio
async def test_a_member_lost_in_the_opening_phase_never_seals(tmp_path):
    agents = [FakeAgent("a", "X"), FakeAgent("b", "X"), UnavailableFake("c", "X")]
    report = await Committee(agents, min_quorum=2, root=tmp_path).consider("problem")

    assert set(report.opening_positions) == {"a", "b"}


@pytest.mark.asyncio
async def test_claims_are_identified_from_the_opening_onward(tmp_path):
    agents = [FakeAgent("a", "X"), FakeAgent("b", "X")]
    report = await Committee(agents, min_quorum=2, root=tmp_path).consider(
        "problem", question_type=QuestionType.GENERAL_DELIBERATION
    )

    opening_claims = report.opening_positions["a"].claims
    assert [c.id for c in opening_claims] == ["a-r0-c1"]
