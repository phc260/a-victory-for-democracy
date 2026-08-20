"""Implementation Notes (v0.1.1).

A note is drafted once, submitted once to every participating Committee member,
and ratified only by unanimous approval. There is no autonomous revision loop:
an objection ends the attempt. Notes are advisory records for a human to act on;
nothing here authorizes AVFD to modify a repository.
"""
from __future__ import annotations

import asyncio
from pathlib import Path

from avfd import __version__
from avfd.agents.base import Agent
from avfd.models import (
    CommitteeContext,
    CommitteeRole,
    CommitteeRoster,
    FinalReport,
    ImplementationNote,
    ImplementationNoteRecord,
    NoteProvenance,
    NoteReview,
    RatificationOutcome,
    TerminalStatus,
)
from avfd.storage import CaseStore, case_path, utc_now_iso
# The note flow and the vote count must agree on when two recommendations are
# the same recommendation.
from avfd.voting import normalize_recommendation

NOTE_JSON = "implementation-note.json"
NOTE_MARKDOWN = "implementation-note.md"


class ImplementationNoteError(RuntimeError):
    """The note could not be attempted. Distinct from the Committee rejecting one."""


class CaseNotFoundError(ImplementationNoteError):
    pass


class IneligibleCaseError(ImplementationNoteError):
    pass


class FalseUnanimityError(ImplementationNoteError):
    pass


class MemberUnavailableError(ImplementationNoteError):
    pass


def load_report(root: Path, case_id: str) -> FinalReport:
    """Read a persisted case report. v0.1.0 reports load unchanged."""
    path = case_path(root, case_id) / "report.json"
    if not path.is_file():
        raise CaseNotFoundError(f"No report found for case {case_id}")
    return FinalReport.model_validate_json(path.read_text(encoding="utf-8"))




def check_eligible(report: FinalReport) -> None:
    """Only unanimous cases may produce a note in v0.1.1."""
    if report.status != TerminalStatus.UNANIMOUS_RECOMMENDATION:
        raise IneligibleCaseError(
            f"Case {report.case_id} concluded {report.status}; "
            f"only {TerminalStatus.UNANIMOUS_RECOMMENDATION} cases are eligible for an implementation note"
        )


def carried_motion(report: FinalReport) -> str:
    """The motion every participating member voted for, or "" if they voted on none.

    Unanimity is a fact about the ballots, not about the prose. `tally_votes` forms
    blocs on motion identity precisely so that two members wanting the same thing in
    different words are one bloc — reading the agreement back off the wording would
    undo that at the last step, and refuse a note to exactly the cases motions were
    introduced to make legible.

    Deliberately strict: every participating member must appear in the majority, and
    nobody may dissent. A member that abstained, or that is not accounted for in the
    tally, is not a member that agreed.
    """
    tally = report.tally
    if tally is None or not tally.majority_motion or tally.dissenting_members:
        return ""
    if set(tally.majority_members) != set(report.participating_agents):
        return ""
    text = next((m.text for m in report.motions if m.id == tally.majority_motion), "")
    # The register is authoritative for the wording; the tally's recommendation is
    # the mover's prose, and stands in only for a report that carries no register.
    return text or tally.majority_recommendation or ""


def verify_shared_recommendation(report: FinalReport) -> str:
    """Confirm the recorded status is backed by something actually shared.

    Two ways a Committee can share a conclusion, checked in that order: it voted for
    one motion, or — for a report from before motions existed, or one whose members
    moved nothing — it left one recommendation in one form of words.
    """
    if not report.participating_agents:
        raise FalseUnanimityError(f"Case {report.case_id} records no participating agents")

    missing = sorted(n for n in report.participating_agents if n not in report.recommendations)
    if missing:
        raise FalseUnanimityError(
            f"Case {report.case_id} is recorded unanimous but has no final recommendation for: {', '.join(missing)}"
        )

    motion = carried_motion(report)
    if motion:
        return motion

    distinct = {normalize_recommendation(report.recommendations[n]) for n in report.participating_agents}
    if len(distinct) > 1:
        raise FalseUnanimityError(
            f"Case {report.case_id} is recorded unanimous but its {len(report.participating_agents)} "
            f"participating agents left {len(distinct)} different recommendations, "
            f"and voted for no common motion"
        )
    return report.recommendations[report.participating_agents[0]]


def seat_members(agents: list[Agent], report: FinalReport) -> list[Agent]:
    """Map the case's participating agents onto supplied adapters, preserving case order."""
    by_name = {a.name: a for a in agents}
    absent = sorted(n for n in report.participating_agents if n not in by_name)
    if absent:
        raise MemberUnavailableError(
            f"Case {report.case_id} was decided by {', '.join(report.participating_agents)}; "
            f"not supplied: {', '.join(absent)}"
        )
    return [by_name[n] for n in report.participating_agents]


def roster_for(report: FinalReport) -> CommitteeRoster:
    """The roster that decided a case.

    Reports written before rosters existed carry only the participating agents; for
    those, membership is taken to be exactly who participated, which is the only
    claim the record actually supports.
    """
    if report.committee is not None:
        return report.committee
    return CommitteeRoster(
        voting_members=list(report.participating_agents),
        participating_members=list(report.participating_agents),
        unavailable_members=[],
        minimum_quorum=len(report.participating_agents),
        question_type=report.question_type,
        attached_members=list(report.participating_agents),
    )


async def ratify_implementation_note(
    agents: list[Agent],
    case_id: str,
    *,
    root: Path | None = None,
) -> ImplementationNoteRecord:
    """Draft one note and put it to a single ratification vote."""
    root = root or Path.cwd()
    report = load_report(root, case_id)
    check_eligible(report)
    shared = verify_shared_recommendation(report)
    members = seat_members(agents, report)

    availability = await asyncio.gather(*(m.available() for m in members))
    unavailable = sorted(m.name for m, ok in zip(members, availability) if not ok)
    if unavailable:
        raise MemberUnavailableError(
            f"Every participating member must be available to ratify; unavailable: {', '.join(unavailable)}"
        )

    roster = roster_for(report)

    def context(agent, role: CommitteeRole) -> CommitteeContext:
        # The evidence and the docket travel with the note, so a member ratifying it
        # is looking at the same record it deliberated over — including the questions
        # the Committee never settled, which belong in the note's own unresolved list.
        return CommitteeContext(
            case_id=report.case_id,
            identity=agent.name,
            role=role,
            roster=roster,
            profile=agent.profile,
            evidence=list(report.evidence),
            disputed_questions=list(report.disputed_questions),
        )

    drafter = members[0]
    # The drafter is a voting member acting in a drafting capacity; the reviews it
    # then faces are cast as votes. The role names which hat is being worn.
    draft = await drafter.draft_note(
        context(drafter, CommitteeRole.NOTE_DRAFTER), report.problem, report, shared
    )
    note = ImplementationNote(
        **draft.model_dump(),
        provenance=NoteProvenance(
            case_id=report.case_id,
            source_status=report.status,
            shared_recommendation=shared,
            drafted_by=drafter.name,
            participating_agents=list(report.participating_agents),
            avfd_version=__version__,
            generated_at=utc_now_iso(),
            question_type=report.question_type,
            # The note is handed to a human, who hands the work to an executor. AVFD
            # names one from the case's own witnesses and applies nothing itself.
            executors=list(roster.executors),
            witnesses=list(roster.witnesses),
            executor_conflict=roster.executor_conflict,
        ),
    )

    # One pass, every member, no second draft.
    reviews = sorted(
        await asyncio.gather(*(
            m.review_note(context(m, CommitteeRole.VOTING_MEMBER), report.problem, note) for m in members
        )),
        key=lambda r: r.agent,
    )
    outcome = (
        RatificationOutcome.RATIFIED
        if reviews and all(r.is_approval for r in reviews)
        else RatificationOutcome.REJECTED
    )

    record = ImplementationNoteRecord(case_id=report.case_id, outcome=outcome, note=note, reviews=reviews)
    store = CaseStore(root, report.case_id)
    store.write(NOTE_JSON, record)
    if outcome is RatificationOutcome.RATIFIED:
        store.write_text(NOTE_MARKDOWN, render_markdown(record))
    else:
        # Never leave a ratified rendering standing next to a rejected record.
        (store.path / NOTE_MARKDOWN).unlink(missing_ok=True)
    return record


def _section(title: str, items: list[str]) -> str:
    if not items:
        return f"## {title}\n\n_None recorded._\n"
    body = "\n".join(f"- {item}" for item in items)
    return f"## {title}\n\n{body}\n"


def render_markdown(record: ImplementationNoteRecord) -> str:
    """Render a note from its canonical record. Pure: same record, same bytes."""
    note = record.note
    p = note.provenance
    # Who gave evidence and who might carry the note out are recorded where present,
    # and simply absent from older notes rather than rendered empty.
    caveat = (
        " — also a voting member of this case; the Prime Minister should approve before "
        "it implements a recommendation it voted for"
        if p.executor_conflict else ""
    )
    appointments = "".join([
        f"**Evidence from (non-voting):** {', '.join(p.witnesses)}  \n" if p.witnesses else "",
        f"**Suggested executor:** {', '.join(p.executors)}{caveat}  \n" if p.executors else "",
    ])
    parts = [
        f"# Implementation Note — case {record.case_id}\n",
        f"**Outcome:** {record.outcome}  \n"
        f"**Drafted by:** {p.drafted_by}  \n"
        f"**Reviewed by:** {', '.join(p.participating_agents)}  \n"
        f"{appointments}"
        f"**Source status:** {p.source_status}  \n"
        f"**Question type:** {p.question_type}  \n"
        f"**Generated:** {p.generated_at} (AVFD v{p.avfd_version})\n",
        f"## Objective\n\n{note.objective}\n",
        f"## Agreed recommendation\n\n{p.shared_recommendation}\n",
        _section("Required changes", note.required_changes),
        _section("Constraints", note.constraints),
        _section("Acceptance criteria", note.acceptance_criteria),
        _section("Verification", note.verification),
        _section("Unresolved questions", note.unresolved_questions),
        "## Review\n\n" + "\n".join(
            f"- **{r.agent}** — {'approved' if r.is_approval else 'objected'}"
            + (f": {'; '.join(r.objections)}" if r.objections else (f": {r.comment}" if r.comment else ""))
            for r in record.reviews
        ) + "\n",
        "---\n\nThis note is advisory. It records what the Committee agreed; it does not\n"
        "authorize AVFD to modify any repository. An executor named above is a suggestion\n"
        "to the reader about who should do the work, not an instruction AVFD will carry out.\n"
        "The Committee advises. The Prime Minister decides.\n",
    ]
    return "\n".join(parts)
