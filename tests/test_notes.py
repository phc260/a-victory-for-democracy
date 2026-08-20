import json

import pytest

from avfd.engine import Committee
from avfd.models import ImplementationNoteRecord, RatificationOutcome, TerminalStatus
from avfd.notes import (
    NOTE_JSON,
    NOTE_MARKDOWN,
    CaseNotFoundError,
    FalseUnanimityError,
    IneligibleCaseError,
    MemberUnavailableError,
    load_report,
    ratify_implementation_note,
    render_markdown,
)
from fakes import NoteFake

CASE_ID = "20260101T000000Z"


def write_report(tmp_path, *, case_id=CASE_ID, status="UNANIMOUS_RECOMMENDATION",
                 agents=("a", "b"), recommendations=None, problem="problem"):
    """Write a report.json containing exactly the v0.1.0 field set."""
    if recommendations is None:
        recommendations = {name: "Adopt X" for name in agents}
    payload = {
        "case_id": case_id,
        "problem": problem,
        "status": status,
        "rounds": 1,
        "participating_agents": list(agents),
        "recommendations": recommendations,
        "rationale": "a: fake assessment; b: fake assessment",
    }
    case_dir = tmp_path / ".avfd" / "cases" / case_id
    case_dir.mkdir(parents=True, exist_ok=True)
    (case_dir / "report.json").write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return case_dir


def note_files(case_dir):
    return case_dir / NOTE_JSON, case_dir / NOTE_MARKDOWN


# --- eligibility ------------------------------------------------------------

@pytest.mark.asyncio
@pytest.mark.parametrize("status", ["SPLIT_RECOMMENDATION", "INSUFFICIENT_EVIDENCE", "REFERRED_TO_PRIME_MINISTER"])
async def test_only_unanimous_cases_are_eligible(tmp_path, status):
    case_dir = write_report(tmp_path, status=status)
    agents = [NoteFake("a"), NoteFake("b")]
    with pytest.raises(IneligibleCaseError):
        await ratify_implementation_note(agents, CASE_ID, root=tmp_path)
    assert not any(p.exists() for p in note_files(case_dir))
    assert all(a.draft_calls == 0 for a in agents)


@pytest.mark.asyncio
async def test_unknown_case_is_refused(tmp_path):
    with pytest.raises(CaseNotFoundError):
        await ratify_implementation_note([NoteFake("a")], "nope", root=tmp_path)


# --- false unanimity --------------------------------------------------------

@pytest.mark.asyncio
async def test_differing_recommendations_defeat_recorded_unanimity(tmp_path):
    case_dir = write_report(tmp_path, recommendations={"a": "Adopt X", "b": "Adopt Y"})
    agents = [NoteFake("a"), NoteFake("b")]
    with pytest.raises(FalseUnanimityError):
        await ratify_implementation_note(agents, CASE_ID, root=tmp_path)
    assert not any(p.exists() for p in note_files(case_dir))
    assert all(a.draft_calls == 0 for a in agents)


@pytest.mark.asyncio
async def test_missing_recommendation_defeats_recorded_unanimity(tmp_path):
    write_report(tmp_path, agents=("a", "b"), recommendations={"a": "Adopt X"})
    with pytest.raises(FalseUnanimityError) as exc:
        await ratify_implementation_note([NoteFake("a"), NoteFake("b")], CASE_ID, root=tmp_path)
    assert "b" in str(exc.value)


@pytest.mark.asyncio
async def test_unanimity_tolerates_whitespace_and_case(tmp_path):
    write_report(tmp_path, recommendations={"a": "Adopt X", "b": "adopt   x"})
    record = await ratify_implementation_note([NoteFake("a"), NoteFake("b")], CASE_ID, root=tmp_path)
    assert record.outcome is RatificationOutcome.RATIFIED


# --- membership -------------------------------------------------------------

@pytest.mark.asyncio
async def test_participating_member_must_be_supplied(tmp_path):
    write_report(tmp_path)
    with pytest.raises(MemberUnavailableError):
        await ratify_implementation_note([NoteFake("a")], CASE_ID, root=tmp_path)


@pytest.mark.asyncio
async def test_participating_member_must_be_available(tmp_path):
    write_report(tmp_path)

    class Offline(NoteFake):
        async def available(self):
            return False

    with pytest.raises(MemberUnavailableError):
        await ratify_implementation_note([NoteFake("a"), Offline("b")], CASE_ID, root=tmp_path)


# --- ratification -----------------------------------------------------------

@pytest.mark.asyncio
async def test_unanimous_approval_ratifies(tmp_path):
    case_dir = write_report(tmp_path)
    agents = [NoteFake("a"), NoteFake("b")]
    record = await ratify_implementation_note(agents, CASE_ID, root=tmp_path)

    assert record.outcome is RatificationOutcome.RATIFIED
    assert [r.agent for r in record.reviews] == ["a", "b"]
    assert record.note.provenance.drafted_by == "a"
    assert record.note.provenance.source_status is TerminalStatus.UNANIMOUS_RECOMMENDATION
    assert record.note.provenance.shared_recommendation == "Adopt X"
    assert all(p.exists() for p in note_files(case_dir))


@pytest.mark.asyncio
async def test_single_objection_rejects_without_revision(tmp_path):
    case_dir = write_report(tmp_path)
    agents = [NoteFake("a"), NoteFake("b", approves=False, objections=["assumes an unbuilt API"])]
    record = await ratify_implementation_note(agents, CASE_ID, root=tmp_path)

    json_path, md_path = note_files(case_dir)
    assert record.outcome is RatificationOutcome.REJECTED
    assert json_path.exists(), "the rejection is still part of the record"
    assert not md_path.exists(), "a rejected note is not rendered as guidance"
    assert [a.draft_calls for a in agents] == [1, 0], "no second draft is attempted"


@pytest.mark.asyncio
async def test_rejection_clears_a_previously_ratified_rendering(tmp_path):
    case_dir = write_report(tmp_path)
    _, md_path = note_files(case_dir)

    await ratify_implementation_note([NoteFake("a"), NoteFake("b")], CASE_ID, root=tmp_path)
    assert md_path.exists()

    record = await ratify_implementation_note(
        [NoteFake("a"), NoteFake("b", approves=False, objections=["on reflection, no"])],
        CASE_ID, root=tmp_path,
    )
    assert record.outcome is RatificationOutcome.REJECTED
    assert not md_path.exists(), "the stale ratified note must not outlive its rejection"


@pytest.mark.asyncio
async def test_approval_contradicted_by_objections_is_not_approval(tmp_path):
    write_report(tmp_path)
    agents = [NoteFake("a"), NoteFake("b", approves=True, objections=["this is unverifiable"])]
    record = await ratify_implementation_note(agents, CASE_ID, root=tmp_path)
    assert record.outcome is RatificationOutcome.REJECTED


@pytest.mark.asyncio
async def test_termination_is_bounded_to_one_draft_and_one_review_each(tmp_path):
    write_report(tmp_path, agents=("a", "b", "c"),
                 recommendations={n: "Adopt X" for n in ("a", "b", "c")})
    agents = [NoteFake("a"), NoteFake("b"), NoteFake("c")]
    await ratify_implementation_note(agents, CASE_ID, root=tmp_path)

    assert sum(a.draft_calls for a in agents) == 1
    assert [a.review_calls for a in agents] == [1, 1, 1]


@pytest.mark.asyncio
async def test_every_member_reviews_the_same_draft(tmp_path):
    write_report(tmp_path)
    agents = [NoteFake("a"), NoteFake("b")]
    record = await ratify_implementation_note(agents, CASE_ID, root=tmp_path)
    seen = [a.reviewed_notes[0] for a in agents]
    assert all(n == record.note for n in seen)


# --- persistence and rendering ---------------------------------------------

@pytest.mark.asyncio
async def test_record_round_trips_through_canonical_json(tmp_path):
    case_dir = write_report(tmp_path)
    record = await ratify_implementation_note([NoteFake("a"), NoteFake("b")], CASE_ID, root=tmp_path)

    json_path, _ = note_files(case_dir)
    reloaded = ImplementationNoteRecord.model_validate_json(json_path.read_text(encoding="utf-8"))
    assert reloaded == record


@pytest.mark.asyncio
async def test_markdown_is_deterministically_derived_from_the_json(tmp_path):
    case_dir = write_report(tmp_path)
    await ratify_implementation_note([NoteFake("a"), NoteFake("b")], CASE_ID, root=tmp_path)

    json_path, md_path = note_files(case_dir)
    reloaded = ImplementationNoteRecord.model_validate_json(json_path.read_text(encoding="utf-8"))
    assert render_markdown(reloaded) == render_markdown(reloaded)
    assert render_markdown(reloaded) == md_path.read_text(encoding="utf-8")


@pytest.mark.asyncio
async def test_rendered_note_states_it_is_advisory(tmp_path):
    case_dir = write_report(tmp_path)
    await ratify_implementation_note([NoteFake("a"), NoteFake("b")], CASE_ID, root=tmp_path)
    text = (case_dir / NOTE_MARKDOWN).read_text(encoding="utf-8")

    assert "advisory" in text
    assert "does not" in text and "authorize" in text
    for heading in ("Objective", "Required changes", "Constraints",
                    "Acceptance criteria", "Verification", "Unresolved questions"):
        assert f"## {heading}" in text


# --- v0.1.0 compatibility ---------------------------------------------------

def test_v010_report_still_loads(tmp_path):
    write_report(tmp_path)
    report = load_report(tmp_path, CASE_ID)
    assert report.status is TerminalStatus.UNANIMOUS_RECOMMENDATION
    assert report.participating_agents == ["a", "b"]


@pytest.mark.asyncio
async def test_case_produced_by_the_v010_engine_can_be_written_up(tmp_path):
    agents = [NoteFake("a", "Adopt X"), NoteFake("b", "Adopt X")]
    report = await Committee(agents, root=tmp_path).consider("problem")
    assert report.status is TerminalStatus.UNANIMOUS_RECOMMENDATION

    record = await ratify_implementation_note(agents, report.case_id, root=tmp_path)
    assert record.outcome is RatificationOutcome.RATIFIED
    assert record.case_id == report.case_id


@pytest.mark.asyncio
async def test_note_does_not_disturb_existing_case_records(tmp_path):
    case_dir = write_report(tmp_path)
    before = (case_dir / "report.json").read_text(encoding="utf-8")
    await ratify_implementation_note([NoteFake("a"), NoteFake("b")], CASE_ID, root=tmp_path)
    assert (case_dir / "report.json").read_text(encoding="utf-8") == before


# --- unanimity on a motion, not on a form of words --------------------------

def with_motion(tmp_path, *, motion_id="M1", motion_text="Adopt the bundle",
                majority=("a", "b"), dissenting=(), recommendations=None):
    """A report whose members voted by motion identifier rather than by prose."""
    case_dir = write_report(tmp_path, recommendations=recommendations or {
        "a": "Adopt the bundle", "b": "Adopt bundle A, then B",
    })
    payload = json.loads((case_dir / "report.json").read_text())
    payload["motions"] = [{
        "id": motion_id, "text": motion_text,
        "moved_by": list(majority), "supported_by": list(majority),
    }]
    payload["tally"] = {
        "majority_members": list(majority),
        "dissenting_members": list(dissenting),
        "majority_recommendation": "Adopt the bundle",
        "majority_motion": motion_id,
        "unanimous": not dissenting,
        "decision_rule": "strict majority",
    }
    (case_dir / "report.json").write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return case_dir


@pytest.mark.asyncio
async def test_one_motion_in_two_forms_of_words_is_still_unanimity(tmp_path):
    """The case motions exist for. Counting blocs by motion and then reading the
    agreement back off the prose would refuse a note to exactly those cases."""
    with_motion(tmp_path)
    record = await ratify_implementation_note([NoteFake("a"), NoteFake("b")], CASE_ID, root=tmp_path)

    assert record.outcome is RatificationOutcome.RATIFIED
    assert record.note.provenance.shared_recommendation == "Adopt the bundle", \
        "the motion's registered wording, not one member's prose"


@pytest.mark.asyncio
async def test_a_dissent_still_defeats_a_motion_recorded_unanimous(tmp_path):
    with_motion(tmp_path, majority=("a",), dissenting=("b",))
    with pytest.raises(FalseUnanimityError):
        await ratify_implementation_note([NoteFake("a"), NoteFake("b")], CASE_ID, root=tmp_path)


@pytest.mark.asyncio
async def test_a_member_outside_the_majority_defeats_it_too(tmp_path):
    """Everyone who sat must have voted for it — an abstainer did not agree."""
    with_motion(tmp_path, majority=("a",))
    with pytest.raises(FalseUnanimityError) as exc:
        await ratify_implementation_note([NoteFake("a"), NoteFake("b")], CASE_ID, root=tmp_path)
    assert "no common motion" in str(exc.value)


@pytest.mark.asyncio
async def test_a_report_with_no_motions_is_still_read_on_its_prose(tmp_path):
    """v0.1.0-era reports carry no tally and no register, and must still ratify."""
    write_report(tmp_path, recommendations={"a": "Adopt X", "b": "Adopt X"})
    record = await ratify_implementation_note([NoteFake("a"), NoteFake("b")], CASE_ID, root=tmp_path)
    assert record.outcome is RatificationOutcome.RATIFIED
    assert record.note.provenance.shared_recommendation == "Adopt X"
