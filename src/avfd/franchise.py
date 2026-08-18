"""Who is entitled to vote on what.

Kept apart from the engine so the membership rule can be read, and tested, without
running a deliberation — the same separation `voting.py` gives the arithmetic.

The rule in one line:

    Agents may vote on questions for which their execution environment provides
    relevant evidence; execution capability itself does not confer superior
    voting weight.

Membership is therefore a function of the *question*, not a standing classification
of the agent. The same coding agent is excluded from a policy question and seated on
a bug reproduction, and in neither case does it out-vote anyone.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Mapping

from avfd.models import AgentProfile, Chamber, QuestionType

# Reasons, written once so the terminal, the case record, and the prompt handed to
# each member all say the same thing.
NO_DELIBERATION = "holds no deliberation capability"
HARNESS_BIAS = (
    "sits in an execution harness whose behaviour could bias a general-governance "
    "answer; not seated for general deliberation"
)
NO_EXECUTABLE_EVIDENCE = (
    "has no execution environment, so cannot produce reproducible evidence on a "
    "purely engineering question"
)

GENERAL_NOTE = (
    "General deliberation: reasoning models govern by default. Members without an "
    "execution harness are seated."
)
ENGINEERING_NOTE = (
    "Engineering question: members whose execution environment can produce "
    "reproducible evidence are seated."
)
MIXED_NOTE = (
    "Mixed question: a joint committee. The engineering chamber answers what the "
    "code does; the general chamber answers what should be accepted."
)
GENERAL_FALLBACK_NOTE = (
    "The general chamber cannot reach quorum on its own. Execution-harness members "
    "are seated to make up the numbers, and this session is not a finding of the "
    "preferred committee for a governance question."
)
ENGINEERING_FALLBACK_NOTE = (
    "The engineering chamber cannot reach quorum on its own. Members with no "
    "execution environment are seated to make up the numbers, and their conclusions "
    "about what the code does are unverified."
)
ONE_CHAMBER_NOTE = (
    "Joint committee incomplete: only one chamber is represented. The absent "
    "chamber's concerns are unrepresented in this record."
)


@dataclass(frozen=True)
class Selection:
    """The committee chosen for one question, and the reasons behind it."""
    question_type: QuestionType
    seated: list[str]
    chambers: dict[str, Chamber]
    excluded: dict[str, str] = field(default_factory=dict)
    note: str = ""
    fallback: bool = False

    def chamber_members(self, chamber: Chamber) -> list[str]:
        return [m for m in self.seated if self.chambers.get(m) is chamber]


def _split(profiles: Mapping[str, AgentProfile]) -> tuple[list[str], list[str], dict[str, str]]:
    """Partition attached agents into the two chambers, in configuration order."""
    general, engineering, excluded = [], [], {}
    for name, profile in profiles.items():
        if not profile.can_deliberate:
            excluded[name] = NO_DELIBERATION
        elif profile.has_execution_environment:
            engineering.append(name)
        else:
            general.append(name)
    return general, engineering, excluded


def select(
    profiles: Mapping[str, AgentProfile],
    question_type: QuestionType,
    *,
    available: set[str] | None = None,
    quorum: int = 1,
) -> Selection:
    """Choose the committee for one question.

    `available` and `quorum` are consulted only to decide whether the *preferred*
    committee can be formed at all. Enfranchisement itself does not depend on
    availability: a member entitled to sit but absent is recorded as unavailable,
    not as excluded.
    """
    general, engineering, excluded = _split(profiles)
    chambers = {
        **{n: Chamber.GENERAL for n in general},
        **{n: Chamber.ENGINEERING for n in engineering},
    }

    def present(members: list[str]) -> bool:
        return bool(members) and (available is None or any(m in available for m in members))

    def viable(members: list[str]) -> bool:
        """Enough of this chamber is here to deliberate at all."""
        here = members if available is None else [m for m in members if m in available]
        return len(here) >= max(quorum, 1)

    if question_type is QuestionType.MIXED:
        seated = [n for n in profiles if n in chambers]
        incomplete = not (present(general) and present(engineering))
        return Selection(
            question_type=question_type,
            seated=seated,
            chambers=chambers,
            excluded=excluded,
            note=MIXED_NOTE + ("\n" + ONE_CHAMBER_NOTE if incomplete else ""),
            fallback=incomplete,
        )

    if question_type is QuestionType.GENERAL_DELIBERATION:
        preferred, other, reason = general, engineering, HARNESS_BIAS
        note, fallback_note = GENERAL_NOTE, GENERAL_FALLBACK_NOTE
    else:
        preferred, other, reason = engineering, general, NO_EXECUTABLE_EVIDENCE
        note, fallback_note = ENGINEERING_NOTE, ENGINEERING_FALLBACK_NOTE

    if viable(preferred) or not other:
        # Either the right room can sit, or there is no other room to widen to. A
        # committee too small to deliberate is not disguised by seating the wrong
        # members: the roster reports the shortfall as a lost quorum.
        seated = [n for n in profiles if n in preferred]
        return Selection(
            question_type=question_type,
            seated=seated,
            chambers=chambers,
            excluded={**excluded, **{n: reason for n in other}},
            note=note,
        )

    # The preferred committee cannot be formed. Rather than refuse the question, the
    # franchise widens to the other chamber and the record says plainly that this is
    # not the right room. Preferred members stay enfranchised, so an absent one is
    # reported as an empty seat rather than quietly written out of the Committee.
    seated = [n for n in profiles if n in preferred or n in other]
    return Selection(
        question_type=question_type,
        seated=seated,
        chambers=chambers,
        excluded=excluded,
        note=note + "\n" + fallback_note,
        fallback=True,
    )
