"""Who may serve, and who does serve.

    Capability determines who may serve. Policy determines who does serve.

Kept apart from the engine, like `franchise.py` and `voting.py`, so the appointment
rule can be read and tested without running a deliberation.

`franchise.py` answers a question about *fitness*: whose capabilities make them
relevant to this kind of question. That is necessary for a seat and not sufficient
for one. An agent may be perfectly capable of judging a dispute and still have no
business voting on it — it may be the author of the implementation under review, or
its context may be wanted for the work itself rather than for the argument about the
work. Capability is not entitlement, and nothing here reads a capability.

Three standings are kept apart, because an agent may hold more than one and they
carry different powers:

- **Committee Member** — votes. Opens under seal, frames disputed questions,
  challenges, revises, and carries one vote in the tally.
- **Witness** — gives evidence and holds no vote. Summoned by the Committee's docket:
  it sees the questions at issue and answers them with artifacts.
- **Executor** — carries out the decision afterwards. Named in the record, never
  invoked: AVFD writes to no repository, so an Implementation Note says who is to do
  the work and a human hands it over.

    The Committee may summon the Civil Service. The Civil Service does not
    thereby acquire a seat at the table.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Mapping

# Reasons, written once so the terminal, the case record, and the prompt handed to
# the agent itself all give the same account of why it holds no seat.
NOT_APPOINTED = "not appointed to the Committee; may be summoned as a witness"
RECUSED = "recused by the Prime Minister for this case"
APPOINTED = "appointed to this Committee by the Prime Minister"


@dataclass(frozen=True)
class CommitteePolicy:
    """The standing appointment policy, and the Prime Minister's departures from it.

    Empty by default: with no policy, every attached agent the question enfranchises
    may sit, which is what AVFD did before appointments existed.

    `excluded_members` maps an agent to *why* it holds no seat, so the record carries
    the reason rather than a bare absence — reserved for implementation work, author
    of the code under review, out of budget. `allowed_members` is the Prime
    Minister's override and wins: no exclusion here is permanent, and none is a
    property of the agent.

    The resource fields are the hooks for a Treasury that does not exist yet.
    `max_rounds` is enforced by the engine; `token_budget` is **recorded and not
    enforced** — it is carried so a later accounting layer has somewhere to live and
    an existing record to read, and it must not be reported as a limit that held.
    """
    excluded_members: Mapping[str, str] = field(default_factory=dict)
    allowed_members: frozenset[str] = frozenset()
    max_rounds: int | None = None
    token_budget: int | None = None

    def may_sit(self, member: str) -> bool:
        """Is this agent permitted to hold a seat at all?"""
        return member in self.allowed_members or member not in self.excluded_members

    def bar(self, member: str) -> str:
        """Why this agent holds no seat, or "" if it may sit."""
        if self.may_sit(member):
            return ""
        return self.excluded_members.get(member) or NOT_APPOINTED

    def appointed(self, member: str) -> bool:
        """Was this agent seated by an explicit appointment against standing policy?"""
        return member in self.allowed_members and member in self.excluded_members

    def summary(self) -> dict:
        """The policy as it goes into the case record."""
        return {
            "excluded_members": dict(self.excluded_members),
            "allowed_members": sorted(self.allowed_members),
            "max_rounds": self.max_rounds,
            # Declared, not enforced. Recorded so a future Treasury has a history.
            "token_budget": self.token_budget,
            "token_budget_enforced": False,
        }

    def with_appointments(
        self, allow: list[str] | None = None, recuse: Mapping[str, str] | None = None
    ) -> "CommitteePolicy":
        """This policy, as the Prime Minister has amended it for one case."""
        return CommitteePolicy(
            excluded_members={**self.excluded_members, **dict(recuse or {})},
            allowed_members=self.allowed_members | frozenset(allow or []),
            max_rounds=self.max_rounds,
            token_budget=self.token_budget,
        )


NO_POLICY = CommitteePolicy()
