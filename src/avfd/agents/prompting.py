from __future__ import annotations
import json
from avfd.models import (
    Appointment,
    CommitteeContext,
    EvidenceKind,
    EvidenceStance,
    FinalReport,
    ImplementationNote,
    Position,
    QuestionType,
    Revision,
)
from avfd.voting import SOLE_MEMBER

RULES = """You are a member of a deliberative committee. You advise; you do not act.\nDo not edit files, apply patches, or run destructive commands, and do not claim authority over the human decision-maker.\nReturn ONLY valid JSON matching the requested shape.\nBe willing to change your mind when another argument is stronger.\n"""

# Phase instructions. Kept as named constants so the protocol reads in one place
# and no adapter can quietly reword what the Committee is told.
INDEPENDENCE = (
    "You know the identities of the other Committee members, but their current "
    "positions have not been provided. Form your initial position independently.\n"
    "Every member is answering this at the same moment, under seal. Your answer is "
    "committed and preserved verbatim before any member sees another's, and a later "
    "change of position will be read against it. Set down what you actually think "
    "now; there is nothing here to converge on yet."
)
# Asked of every claim. A proposition whose proponent cannot say how to refute it is
# advocacy, and the Committee counts how many of those it was handed.
FALSIFICATION = (
    "For each claim, state what would make you withdraw it: the experiment, "
    "measurement, or observation whose result would change your mind, and which "
    "result that would be. Write 'none' only where you genuinely hold one that no "
    "outcome could refute, and expect that to be recorded."
)
CROSS_EXAMINATION = (
    "Challenge the reasoning and evidence of the other Committee members. "
    "Do not challenge their membership or authority merely to resist a differing view."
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

# The constitutional rule that makes membership question-dependent. Every member is
# told it, whichever chamber it sits in.
EQUAL_WEIGHT = (
    "Every seated member carries one vote.\n"
    "Capability decides which questions you may sit on. It never decides how much\n"
    "your vote weighs, and the ability to modify code confers no additional authority."
)

# What each kind of question is for, in the Committee's own words.
QUESTION_STANDING = {
    QuestionType.GENERAL_DELIBERATION: (
        "This is a question of judgement — design, policy, risk, tradeoffs, or what\n"
        "should be accepted. It is not settled by running anything."
    ),
    QuestionType.ENGINEERING: (
        "This is a question about what the code actually does. It is settled by\n"
        "evidence another member could reproduce, not by preference."
    ),
    QuestionType.MIXED: (
        "This question has an engineering part and a judgement part, and sits before a\n"
        "joint Committee. Separate the two: what the system does is established by\n"
        "evidence; what should be accepted is decided by argument."
    ),
}

EXECUTION_STANDING = (
    "You hold an execution environment. You may read the repository and run\n"
    "non-destructive commands to establish what the system actually does.\n"
    "Changing the repository is out of order: a patch you would propose is submitted\n"
    "as evidence, never applied. Report only findings you have actually produced."
)
NO_EXECUTION_STANDING = (
    "You hold no execution environment: no repository, no shell, no test runner.\n"
    "Do not report test results, benchmarks, or file contents as though you had\n"
    "observed them. Where the answer turns on what the code does, say what evidence\n"
    "would settle it and leave its production to the members who can."
)
# What an agent is *for this case*, as distinct from what it can do. A witness that
# built the thing under discussion is the most useful witness available and the worst
# possible judge of it, and is told so in those terms.
MEMBER_STANDING = (
    "You are one voting member of this Committee.\n"
    "The other voting members are independent peers."
)
WITNESS_STANDING = (
    "You are a witness before this Committee, not a member of it.\n"
    "You were summoned for what you can establish, not for your view of the outcome.\n"
    "You hold no vote, you will not be asked for a recommendation, and nothing you\n"
    "report will be counted as support for one.\n"
    "Answer the Committee's disputed questions with artifacts: run it, measure it,\n"
    "reproduce it, read the source, and report what you observed — including whatever\n"
    "cuts against the position you would have argued for.\n"
    "If you wrote or changed the code under discussion, say what you know about it\n"
    "plainly. Explaining your own work is what a witness is for. Defending it is not."
)
EVIDENCE_STANDARD = (
    "Statements about what a system actually does belong in the evidence record:\n"
    "test results, benchmarks, diffs, failing examples, corpus measurements,\n"
    "profiler output, static analysis, or a command another member could re-run.\n"
    "An assertion nobody can reproduce gains nothing from having been made by a\n"
    "member that could have reproduced it."
)


# What a vote is. Kept apart from the prose so two members who want the same thing
# are one bloc however differently they explain themselves.
MOTION_STANDING = (
    "State your position as a MOTION: one short sentence naming the decision you are\n"
    "for, in the form a committee would put to a vote. Your reasoning goes in the\n"
    "recommendation and claims, not in the motion.\n"
    "Votes are counted on motion identity, not on wording. Where another member has\n"
    "already moved what you want, support it by its identifier rather than rewording\n"
    "it — rewording is how a Committee that agrees reports itself as divided."
)
DISPOSITION_STANDING = (
    "You may instead decline to vote for any motion: 'abstain' if you hold no view\n"
    "you are prepared to have counted, 'insufficient-evidence' if nothing before the\n"
    "Committee settles the matter. Neither is a failure, and neither is counted\n"
    "towards any motion carrying."
)


def motions_block(context: CommitteeContext) -> str:
    """The motions on the table, numbered. Absent from the opening round by design."""
    if not context.motions:
        return "MOTIONS BEFORE THE COMMITTEE\n\n(none moved yet)\n"
    entries = "\n".join(
        f"- {m.id}: {m.text}"
        + (f"  [moved by {', '.join(context.roster.labels(m.moved_by))}]" if m.moved_by else "")
        for m in context.motions
    )
    return (
        "MOTIONS BEFORE THE COMMITTEE\n\n"
        "Support one by its identifier, or move a new one. Supporting an existing\n"
        "motion is not a concession — it is how agreement is recorded.\n\n"
        f"{entries}\n"
    )


def _bullets(names: list[str]) -> str:
    return "\n".join(f"- {name}" for name in names) if names else "- None"


def _indent(text: str) -> str:
    return "\n".join(f"- {line}" for line in text.splitlines() if line.strip())


def standing_for(context: CommitteeContext) -> str:
    """What this member may and may not do, given what it can do."""
    return EXECUTION_STANDING if context.profile.has_execution_environment else NO_EXECUTION_STANDING


def committee_context_block(context: CommitteeContext) -> str:
    """Render the authoritative institutional context for one agent.

    Every adapter renders through this function, so each member receives the same
    roster, the same question type, and the same account of why this Committee was
    convened — rather than constructing its own interpretation of who is present.
    """
    roster = context.roster
    degraded = (
        "\nCOMMITTEE STATUS: DEGRADED\n"
        "A seat is empty for this case. Agreement among those present is not\n"
        "agreement of the full Committee, and must not be presented as such.\n"
        if roster.degraded else ""
    )
    fallback = (
        "\nCOMMITTEE STATUS: FALLBACK MEMBERSHIP\n"
        "The preferred Committee for this kind of question could not be formed.\n"
        "Record this limitation in your position rather than answering past it.\n"
        if roster.franchise_fallback else ""
    )
    # A member sitting alone is told so. Left unsaid, it would write as though it had
    # been agreed with, and the one thing a room of one cannot report is agreement.
    # The instruction that follows is addressed to whoever holds the seat; a witness
    # is told the condition, since it bears on the record, and not told to argue with
    # itself about a recommendation it will never make.
    sitting_alone = context.appointment is Appointment.MEMBER and roster.sole_member
    alone = (
        "\nCOMMITTEE STATUS: SOLE MEMBER\n"
        f"{SOLE_MEMBER}\n"
        + (
            "Nobody will cross-examine what you write. Do the adversarial work yourself:\n"
            "state the strongest case against your own recommendation, and say what you\n"
            "would want a second member to test. Do not write as though the Committee\n"
            "concurred.\n"
            if sitting_alone else ""
        )
        if roster.sole_member else ""
    )
    excluded = (
        "\n".join(f"- {roster.label(m)} — {reason}" for m, reason in roster.excluded_members.items())
        or "- None"
    )
    chambers = _bullets([str(c) for c in roster.chambers_represented])
    # Named so the Committee knows what it may ask for. A member that wants a test run
    # raises the question on the docket; the witnesses answer it with artifacts.
    witnesses = (
        "\nWitnesses the Committee may summon (non-voting):\n"
        f"{_bullets(roster.labels(roster.witnesses))}\n"
        if roster.witnesses else ""
    )
    standing = MEMBER_STANDING if context.appointment is Appointment.MEMBER else WITNESS_STANDING
    return (
        "COMMITTEE CONTEXT\n\n"
        f"Case: {context.case_id}\n\n"
        f"Question type:\n- {roster.question_type}\n\n"
        f"{QUESTION_STANDING[roster.question_type]}\n\n"
        f"Why this Committee was convened:\n{_indent(roster.franchise_note)}\n\n"
        f"Voting Committee:\n{_bullets(roster.labels(roster.voting_members))}\n\n"
        f"Your identity:\n- {roster.label(context.identity)}\n\n"
        f"Your role:\n- {context.role}\n\n"
        f"Authority:\n- {context.authority}\n\n"
        f"Your capabilities:\n{_bullets([str(c) for c in context.profile.capabilities])}\n\n"
        f"{standing_for(context)}\n\n"
        f"Participating:\n{_bullets(roster.labels(roster.participating_members))}\n\n"
        f"Unavailable:\n{_bullets(roster.labels(roster.unavailable_members))}\n\n"
        f"Attached but not seated for this question:\n{excluded}\n\n"
        f"Chambers represented:\n{chambers}\n\n"
        f"Attendance:\n- {roster.attendance}\n\n"
        f"Minimum quorum:\n- {roster.minimum_quorum}\n"
        f"{witnesses}"
        f"{degraded}{fallback}{alone}\n"
        f"Your appointment for this case:\n- {context.appointment}\n\n"
        f"{standing}\n\n"
        f"{EQUAL_WEIGHT}\n\n"
        f"{EVIDENCE_STANDARD}\n\n"
        f"{MEMBERSHIP_RULE}\n\n"
        "The Committee advises.\nThe Prime Minister decides.\n"
    )


FRAMING_INSTRUCTION = (
    "The trick is not finding the right answers. It is finding the right questions.\n\n"
    "Every member has now committed an opening position, and they are in front of you.\n"
    "Do not argue them yet. First establish what the Committee actually disagrees\n"
    "about — the propositions underneath the recommendations, which the members would\n"
    "answer differently.\n\n"
    "A good disputed question is specific enough that two members could give opposite\n"
    "answers to it, and — where possible — specific enough that an artifact could\n"
    "settle it. 'Which option is better' is not a disputed question. 'Does accepting\n"
    "digit-root subsection sequences materially reduce citation precision' is.\n\n"
    "Rules for this phase:\n"
    "- Name disagreements that are really there. Do not manufacture a dispute to look\n"
    "  independent, and do not paper one over to look agreeable.\n"
    "- Fasten each question to the claim identifiers it bears on, where you can.\n"
    "- For each question, say what would answer it: the test, measurement, or\n"
    "  comparison. Mark a question that no artifact could settle, and say so plainly —\n"
    "  a question of judgement is not a defective question of fact.\n"
    "- An empty list is a valid answer where the Committee genuinely agrees."
)


def docket_block(context: CommitteeContext) -> str:
    """The disputed questions before the Committee, numbered.

    Carried in the context, so every phase after framing argues the same docket
    rather than each member's private impression of what is at issue.
    """
    if not context.disputed_questions:
        return "DISPUTED QUESTIONS\n\n(none established yet)\n"
    entries = "\n\n".join(
        json.dumps(
            {
                "id": q.id,
                "question": q.question,
                "raised_by": context.roster.labels(q.raised_by),
                "bears_on": q.bears_on,
                "proposed_tests": q.proposed_tests,
                "answerable_by_evidence": q.answerable_by_evidence,
                "status": str(q.status),
            },
            indent=2,
        )
        for q in context.disputed_questions
    )
    return (
        "DISPUTED QUESTIONS\n\n"
        "What the Committee has established it disagrees about. Address these by\n"
        "identifier. A question nobody answers is reported as unresolved.\n\n"
        f"{entries}\n"
    )


def frame_prompt(context: CommitteeContext, problem: str, positions: dict[str, Position]) -> str:
    return _preamble(context) + f'''\n{FRAMING_INSTRUCTION}\n\nProblem:\n{problem}\n\n{all_positions_block(positions, context)}\n{docket_block(context)}\nReturn: {{"disputed_questions": [{{"question": str, "bears_on": [str], "proposed_tests": [str], "answerable_by_evidence": bool}}]}}'''


def evidence_record_block(context: CommitteeContext) -> str:
    """The artifacts put before the Committee so far, attributed and dated by round.

    Carried in the context rather than passed to one phase, so evidence produced in
    an earlier round is in front of every member in every later one.
    """
    if not context.evidence:
        return "EVIDENCE RECORD\n\n(nothing submitted)\n"
    entries = "\n\n".join(
        json.dumps(
            {"member": context.roster.label(e.agent), **e.model_dump(mode="json", exclude={"agent"})},
            indent=2,
        )
        for e in context.evidence
    )
    return (
        "EVIDENCE RECORD\n\n"
        "Submitted by members holding an execution environment. Treat it as testimony\n"
        "that can be checked, not as settled fact: an entry with no reproducible\n"
        "command is worth what its reasoning is worth.\n\n"
        f"{entries}\n"
    )


def _preamble(context: CommitteeContext) -> str:
    return f"{committee_context_block(context)}\n{RULES}"


def proposal_prompt(context: CommitteeContext, problem: str) -> str:
    return _preamble(context) + f'''\n{INDEPENDENCE}\n\n{MOTION_STANDING}\n\n{FALSIFICATION}\n\nProblem:\n{problem}\n\nReturn: {{"motion": str, "recommendation": str, "claims": [{{"statement": str, "reasoning": str, "confidence": 0..1, "evidence": [str], "falsification": [str]}}], "assumptions": [str], "risks": [str], "uncertainties": [str]}}'''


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


def all_positions_block(positions: dict[str, Position], context: CommitteeContext) -> str:
    """Every position, including the member's own — used when gathering evidence."""
    if not positions:
        return "COMMITTEE POSITIONS\n\n(none submitted)\n"
    sections = "\n\n".join(
        f"{context.roster.label(name)}:\n{json.dumps(position.model_dump(), indent=2)}"
        for name, position in positions.items()
    )
    return f"COMMITTEE POSITIONS\n\n{sections}\n"


EVIDENCE_INSTRUCTION = (
    "Establish what is actually true of the system under discussion.\n"
    "Work through the disputed questions above, starting with the ones an artifact\n"
    "could settle: read the relevant source, run the tests, reproduce the failure,\n"
    "measure the corpus, time the alternatives, or run the analyzer. Report what you\n"
    "observed.\n\n"
    "Rules for this phase:\n"
    "- Submit nothing you did not actually produce. An empty list is a valid answer.\n"
    "- Give the exact command wherever another member could re-run it.\n"
    "- Fasten each artifact to what it bears on: the claim identifiers it tests, and\n"
    "  the disputed question it answers. Unattached findings are hard to weigh.\n"
    "- State which way it cuts. Evidence that undercuts your own position is still\n"
    "  evidence; submit it, marked as undercutting.\n"
    "- A patch is evidence about a fix, not a change to be applied. Do not modify anything."
)


def evidence_prompt(context: CommitteeContext, problem: str, positions: dict[str, Position]) -> str:
    kinds = ", ".join(k.value for k in EvidenceKind)
    stances = ", ".join(s.value for s in EvidenceStance)
    return _preamble(context) + f'''\n{EVIDENCE_INSTRUCTION}\n\nProblem:\n{problem}\n\n{docket_block(context)}\n{all_positions_block(positions, context)}\n{evidence_record_block(context)}\nkind must be one of: {kinds}\nstance must be one of: {stances}\nbears_on takes claim identifiers (the "id" field of a claim). answers takes one disputed question identifier, or "".\n\nReturn: {{"evidence": [{{"kind": str, "finding": str, "stance": str, "bears_on": [str], "answers": str, "command": str, "result": str, "location": str}}]}}'''


def challenge_prompt(context: CommitteeContext, problem: str, positions: dict[str, Position]) -> str:
    block = other_positions_block(positions, context)
    return _preamble(context) + f'''\n{CROSS_EXAMINATION}\n\nProblem:\n{problem}\n\n{block}\n{motions_block(context)}\n{docket_block(context)}\n{evidence_record_block(context)}\nChallenge material weaknesses, and argue the disputed questions by identifier. Where the evidence record settles a point, say so; where a position rests on something unverified, say that. Return: {{"challenges": [{{"target_agent": str, "target_claim": str, "objection": str, "severity": str, "evidence": [str]}}]}}'''


REVISION_ACCOUNTING = (
    "If you are changing your position, say why in one sentence, and name the evidence\n"
    "identifiers that moved you. If you are not changing it, say what would.\n"
    "Whether your position actually moved is determined by comparison, not by what you\n"
    "report here — so report it accurately."
)


def revision_prompt(context: CommitteeContext, problem: str, own: Position, challenges: list[dict]) -> str:
    return _preamble(context) + f'''\n{REVISION_STANDING}\n\n{REVISION_ACCOUNTING}\n\n{DISPOSITION_STANDING}\n\nProblem:\n{problem}\n\nYour prior position:\n{json.dumps(own.model_dump(), indent=2)}\n\nChallenges against it:\n{json.dumps(challenges, indent=2)}\n\n{motions_block(context)}\n{docket_block(context)}\n{evidence_record_block(context)}\nRevise honestly. Evidence submitted since your last position is a legitimate reason to change it.\n\nYour vote this round: set "motion_id" to the identifier of the motion you support, or leave it empty and set "motion" to move a new one. Set "disposition" to "support", "abstain", or "insufficient-evidence".\n\nReturn: {{"motion_id": str, "motion": str, "position": {{"recommendation": str, "disposition": str, "claims": [{{"statement": str, "reasoning": str, "confidence": 0..1, "evidence": [str], "falsification": [str]}}], "assumptions": [str], "risks": [str], "uncertainties": [str]}}, "concessions": [str], "unresolved_objections": [str], "change_reason": str, "prompted_by": [str]}}'''


SUMMONS_STANDING = (
    "You may call a witness. A witness is not a member: it produces artifacts and\n"
    "holds no vote, and it costs real time and context to call, so name one only\n"
    "where an artifact it could produce would actually move the Committee.\n"
    "Name it exactly as listed above. Anything else is disregarded."
)


def assess_prompt(context: CommitteeContext, problem: str, revisions: dict[str, Revision]) -> str:
    data = {k: v.model_dump() for k, v in revisions.items()}
    rounds_left = max(0, context.roster.max_rounds - context.round) if context.roster.max_rounds else None
    ceiling = (
        f"\nThis is round {context.round} of {context.roster.max_rounds}. "
        + (
            "There will be no further round: the Committee concludes on what it now holds.\n"
            if rounds_left == 0 else
            f"Rounds remaining after this one: {rounds_left}.\n"
        )
        if context.roster.max_rounds else ""
    )
    return _preamble(context) + f'''\nProblem:\n{problem}\n\nRevised positions:\n{json.dumps(data, indent=2)}\n\n{motions_block(context)}\n{docket_block(context)}\n{evidence_record_block(context)}{ceiling}\nDecide whether deliberation can conclude. If a disputed question is still open and evidence could settle it, another round is preferable to concluding.\n\nList the identifiers of the disputed questions you consider settled. A question is closed only when every participating member names it, so name a question only where the answer is genuinely established — not merely where you have stopped arguing about it.\n\n{SUMMONS_STANDING}\n\nStatus may be UNANIMOUS_RECOMMENDATION, SPLIT_RECOMMENDATION, INSUFFICIENT_EVIDENCE, REFERRED_TO_PRIME_MINISTER, or null if another round is needed. Return: {{"ready_to_conclude": bool, "status": str|null, "rationale": str, "resolved_questions": [str], "summon": [str]}}'''


NOTE_RULES = """An Implementation Note is advisory. It records what the Committee agreed, for a human to act on.\nIt does not authorize you or AVFD to edit any repository.\nWrite concrete, checkable items. Do not invent agreement the Committee never reached.\n"""


def note_draft_prompt(
    context: CommitteeContext, problem: str, report: FinalReport, shared_recommendation: str
) -> str:
    return _preamble(context) + NOTE_RULES + f'''\nProblem:\n{problem}\n\nThe Committee reached a unanimous recommendation:\n{shared_recommendation}\n\nRecorded rationale:\n{report.rationale}\n\n{docket_block(context)}\nDraft ONE implementation note capturing only what was agreed. Carry any disputed question the Committee did not settle into the note's unresolved questions — agreeing on what to do does not mean every question underneath it was answered. You get one attempt; the other members will vote to ratify or reject it as written.\n\nReturn: {{"objective": str, "required_changes": [str], "constraints": [str], "acceptance_criteria": [str], "verification": [str], "unresolved_questions": [str]}}'''


def note_review_prompt(context: CommitteeContext, problem: str, note: ImplementationNote) -> str:
    data = note.model_dump(mode="json")
    return _preamble(context) + NOTE_RULES + f'''\nProblem:\n{problem}\n\nProposed implementation note:\n{json.dumps(data, indent=2)}\n\nRatify or reject this note as written. There is no revision round: any objection you raise rejects it outright, so object only to material defects — misstatements of what the Committee agreed, unchecked assumptions, or unverifiable criteria. Approve if it is faithful and workable, even if you would have worded it differently.\n\nReturn: {{"approved": bool, "objections": [str], "comment": str}}'''
