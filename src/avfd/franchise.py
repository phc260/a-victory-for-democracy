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

Selection runs in two stages, and this module performs them in this order:

    question → capability matching → eligible candidates
             → appointment policy → the actual Committee

Capability decides fitness; `appointment.CommitteePolicy` decides entitlement. An
agent barred by policy is never seated — not to reach a preferred committee size,
not to fill a chamber, not as a fallback. It is offered to the Committee as a
witness instead, which carries no vote.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Mapping

from avfd.appointment import NO_POLICY, CommitteePolicy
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
NO_FALLBACK_NOTE = (
    "The preferred chamber for this question cannot reach quorum, and this policy "
    "does not authorise seating the other one. No Committee is formed: the matter "
    "goes to the Prime Minister, who may appoint members or authorise a fallback."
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
    # Agents that hold no seat but could give evidence, in configuration order.
    witnesses: list[str] = field(default_factory=list)
    # Seated against standing policy, by the Prime Minister's explicit appointment.
    appointed: list[str] = field(default_factory=list)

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
    policy: CommitteePolicy | None = None,
) -> Selection:
    """Choose the committee for one question.

    `available` and `quorum` are consulted only to decide whether the *preferred*
    committee can be formed at all. Enfranchisement itself does not depend on
    availability: a member entitled to sit but absent is recorded as unavailable,
    not as excluded.

    `policy` is applied first and is not negotiable by anything below it. An agent it
    bars is not a candidate for any chamber, including a fallback one — the whole
    point of the policy would be lost if a shortfall could overturn it.
    """
    policy = policy or NO_POLICY
    barred = {name: policy.bar(name) for name in profiles if not policy.may_sit(name)}
    candidates = {name: p for name, p in profiles.items() if name not in barred}

    selection = _by_capability(
        candidates, question_type,
        available=available, quorum=quorum, allow_fallback=policy.allow_fallback,
    )
    # Anyone holding an execution environment and no seat may still be asked what is
    # actually true — barred by policy, or simply not enfranchised by this question.
    #
    # Except on a question of judgement, which is not settled by running anything.
    # Summoning a harness there would smuggle back in exactly the influence the
    # franchise rule keeps out, one step removed and without a vote attached.
    witnesses = [
        name for name, profile in profiles.items()
        if profile.has_execution_environment
        and name not in selection.seated
        and question_type is not QuestionType.GENERAL_DELIBERATION
    ]
    return replace(
        selection,
        excluded={**barred, **selection.excluded},
        # A chamber is a fact about capability, so a barred agent still has one. It
        # is reported in the chamber it would sit in, not as an agent of no kind.
        chambers={**{n: p.chamber for n, p in profiles.items()}, **selection.chambers},
        witnesses=witnesses,
        appointed=[n for n in selection.seated if policy.appointed(n)],
    )


def _by_capability(
    profiles: Mapping[str, AgentProfile],
    question_type: QuestionType,
    *,
    available: set[str] | None = None,
    quorum: int = 1,
    allow_fallback: bool = False,
) -> Selection:
    """Stage one: who is fit to answer this kind of question."""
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

    if viable(preferred) or not other or not allow_fallback:
        # The right room can sit; or there is no other room to widen to; or widening
        # has not been authorised. A committee too small to deliberate is not
        # disguised by seating members the question did not enfranchise — the
        # shortfall is reported as a lost quorum and the matter goes upward, which is
        # an honest answer where a committee of the wrong specialists is not.
        seated = [n for n in profiles if n in preferred]
        short = other and not viable(preferred) and not allow_fallback
        return Selection(
            question_type=question_type,
            seated=seated,
            chambers=chambers,
            excluded={**excluded, **{n: reason for n in other}},
            note=note + ("\n" + NO_FALLBACK_NOTE if short else ""),
        )

    # The preferred committee cannot be formed, and this policy has authorised
    # widening rather than refusing. The franchise widens to the other chamber and the
    # record says plainly that this is not the right room. Preferred members stay
    # enfranchised, so an absent one is reported as an empty seat rather than quietly
    # written out of the Committee.
    seated = [n for n in profiles if n in preferred or n in other]
    return Selection(
        question_type=question_type,
        seated=seated,
        chambers=chambers,
        excluded=excluded,
        note=note + "\n" + fallback_note,
        fallback=True,
    )
