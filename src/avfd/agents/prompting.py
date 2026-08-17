from __future__ import annotations
import json
from avfd.models import (
    CommitteeContext,
    FinalReport,
    ImplementationNote,
    Position,
    Revision,
)

RULES = """You are a member of a deliberative committee. You advise; you do not act.\nDo not edit files, run destructive commands, or claim authority over the human decision-maker.\nReturn ONLY valid JSON matching the requested shape.\nBe willing to change your mind when another argument is stronger.\n"""

# Phase instructions. Kept as named constants so the protocol reads in one place
# and no adapter can quietly reword what the Committee is told.
INDEPENDENCE = (
    "You know the identities of the other Committee members, but their current "
    "positions have not been provided. Form your initial position independently."
)
CROSS_EXAMINATION = (
    "Challenge the reasoning and evidence of the other Committee members. "
    "Do not challenge their membership or authority merely because you disagree."
)
REVISION_STANDING = (
    "You remain a voting Committee member.\n"
    "You may change your position. Adopting another member's stronger argument is legitimate.\n"
    "You are not required to defend your original proposal.\n"
    "Unresolved disagreement is preferable to artificial consensus."
)
MEMBERSHIP_RULE = (
    "Do not propose an existing Committee member as a new candidate unless the\n"
    "Prime Minister explicitly asks the Committee to reconsider its membership."
)


def _bullets(names: list[str]) -> str:
    return "\n".join(f"- {name}" for name in names) if names else "- None"


def committee_context_block(context: CommitteeContext) -> str:
    """Render the authoritative institutional context for one agent.

    Every adapter renders through this function, so each member receives the same
    roster rather than constructing its own interpretation of who is present.
    """
    roster = context.roster
    degraded = (
        "\nCOMMITTEE STATUS: DEGRADED\n"
        "A seat is empty for this case. Agreement among those present is not\n"
        "agreement of the full Committee, and must not be presented as such.\n"
        if roster.degraded else ""
    )
    return (
        "COMMITTEE CONTEXT\n\n"
        f"Case: {context.case_id}\n\n"
        f"Voting Committee:\n{_bullets(roster.labels(roster.voting_members))}\n\n"
        f"Your identity:\n- {roster.label(context.identity)}\n\n"
        f"Your role:\n- {context.role}\n\n"
        f"Authority:\n- {context.authority}\n\n"
        f"Participating:\n{_bullets(roster.labels(roster.participating_members))}\n\n"
        f"Unavailable:\n{_bullets(roster.labels(roster.unavailable_members))}\n\n"
        f"Attendance:\n- {roster.attendance}\n\n"
        f"Minimum quorum:\n- {roster.minimum_quorum}\n"
        f"{degraded}\n"
        "You are one voting member of this Committee.\n"
        "The other voting members are independent peers.\n\n"
        f"{MEMBERSHIP_RULE}\n\n"
        "The Committee advises.\nThe Prime Minister decides.\n"
    )


def _preamble(context: CommitteeContext) -> str:
    return f"{committee_context_block(context)}\n{RULES}"


def proposal_prompt(context: CommitteeContext, problem: str) -> str:
    return _preamble(context) + f'''\n{INDEPENDENCE}\n\nProblem:\n{problem}\n\nReturn: {{"recommendation": str, "claims": [{{"statement": str, "reasoning": str, "confidence": 0..1}}], "assumptions": [str], "risks": [str], "uncertainties": [str]}}'''


def other_positions_block(positions: dict[str, Position], context: CommitteeContext) -> str:
    """Attribute each position to the member who submitted it."""
    others = {name: p for name, p in positions.items() if name != context.identity}
    if not others:
        return "OTHER COMMITTEE POSITIONS\n\n(none submitted)\n"
    sections = "\n\n".join(
        f"{context.roster.label(name)}:\n{json.dumps(position.model_dump(), indent=2)}"
        for name, position in others.items()
    )
    return f"OTHER COMMITTEE POSITIONS\n\n{sections}\n"


def challenge_prompt(context: CommitteeContext, problem: str, positions: dict[str, Position]) -> str:
    block = other_positions_block(positions, context)
    return _preamble(context) + f'''\n{CROSS_EXAMINATION}\n\nProblem:\n{problem}\n\n{block}\nChallenge material weaknesses. Return: {{"challenges": [{{"target_agent": str, "target_claim": str, "objection": str, "severity": str, "evidence": [str]}}]}}'''


def revision_prompt(context: CommitteeContext, problem: str, own: Position, challenges: list[dict]) -> str:
    return _preamble(context) + f'''\n{REVISION_STANDING}\n\nProblem:\n{problem}\n\nYour prior position:\n{json.dumps(own.model_dump(), indent=2)}\n\nChallenges against it:\n{json.dumps(challenges, indent=2)}\n\nRevise honestly. Return: {{"position": {{"recommendation": str, "claims": [{{"statement": str, "reasoning": str, "confidence": 0..1}}], "assumptions": [str], "risks": [str], "uncertainties": [str]}}, "concessions": [str], "unresolved_objections": [str]}}'''


def assess_prompt(context: CommitteeContext, problem: str, revisions: dict[str, Revision]) -> str:
    data = {k: v.model_dump() for k, v in revisions.items()}
    return _preamble(context) + f'''\nProblem:\n{problem}\n\nRevised positions:\n{json.dumps(data, indent=2)}\n\nDecide whether deliberation can conclude. Status may be UNANIMOUS_RECOMMENDATION, SPLIT_RECOMMENDATION, INSUFFICIENT_EVIDENCE, REFERRED_TO_PRIME_MINISTER, or null if another round is needed. Return: {{"ready_to_conclude": bool, "status": str|null, "rationale": str}}'''


NOTE_RULES = """An Implementation Note is advisory. It records what the Committee agreed, for a human to act on.\nIt does not authorize you or AVFD to edit any repository.\nWrite concrete, checkable items. Do not invent agreement the Committee never reached.\n"""


def note_draft_prompt(
    context: CommitteeContext, problem: str, report: FinalReport, shared_recommendation: str
) -> str:
    return _preamble(context) + NOTE_RULES + f'''\nProblem:\n{problem}\n\nThe Committee reached a unanimous recommendation:\n{shared_recommendation}\n\nRecorded rationale:\n{report.rationale}\n\nDraft ONE implementation note capturing only what was agreed. You get one attempt; the other members will vote to ratify or reject it as written.\n\nReturn: {{"objective": str, "required_changes": [str], "constraints": [str], "acceptance_criteria": [str], "verification": [str], "unresolved_questions": [str]}}'''


def note_review_prompt(context: CommitteeContext, problem: str, note: ImplementationNote) -> str:
    data = note.model_dump(mode="json")
    return _preamble(context) + NOTE_RULES + f'''\nProblem:\n{problem}\n\nProposed implementation note:\n{json.dumps(data, indent=2)}\n\nRatify or reject this note as written. There is no revision round: any objection you raise rejects it outright, so object only to material defects — misstatements of what the Committee agreed, unchecked assumptions, or unverifiable criteria. Approve if it is faithful and workable, even if you would have worded it differently.\n\nReturn: {{"approved": bool, "objections": [str], "comment": str}}'''
