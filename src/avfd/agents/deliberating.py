"""The deliberation phases, written once.

Every adapter differs in exactly one thing: how a prompt is put to its provider and
how the answer comes back. That difference is `_ask`. Everything else — which prompt
each phase uses, how the reply is validated, whose name is stamped on it — is
protocol, and lives here so no adapter can quietly reword it.

An adapter therefore supplies `name`, `profile`, `available()`, and `_ask()`.
"""
from __future__ import annotations

from avfd.agents.base import Agent
from avfd.agents.prompting import (
    assess_prompt,
    challenge_prompt,
    evidence_prompt,
    frame_prompt,
    note_draft_prompt,
    note_review_prompt,
    proposal_prompt,
    revision_prompt,
)
from avfd.models import (
    Assessment,
    Challenge,
    CommitteeContext,
    DisputedQuestion,
    Evidence,
    FinalReport,
    ImplementationNote,
    NoteDraft,
    NoteReview,
    Position,
    Revision,
)


class DeliberatingAgent(Agent):
    async def _ask(self, prompt: str) -> dict:
        """Put one prompt to the provider and return the parsed JSON object."""
        raise NotImplementedError

    async def propose(self, context: CommitteeContext, problem: str) -> Position:
        return Position.model_validate(await self._ask(proposal_prompt(context, problem)))

    async def challenge(
        self, context: CommitteeContext, problem: str, positions: dict[str, Position]
    ) -> list[Challenge]:
        data = await self._ask(challenge_prompt(context, problem, positions))
        return [Challenge(challenger=self.name, **x) for x in data.get("challenges", [])]

    async def revise(
        self, context: CommitteeContext, problem: str, own: Position, challenges: list[Challenge]
    ) -> Revision:
        data = await self._ask(
            revision_prompt(context, problem, own, [c.model_dump() for c in challenges])
        )
        return Revision(agent=self.name, **data)

    async def assess(
        self, context: CommitteeContext, problem: str, revisions: dict[str, Revision]
    ) -> Assessment:
        return Assessment(agent=self.name, **(await self._ask(assess_prompt(context, problem, revisions))))

    async def frame(
        self, context: CommitteeContext, problem: str, positions: dict[str, Position]
    ) -> list[DisputedQuestion]:
        """Name the propositions the Committee actually disagrees about.

        Identity and attribution are the docket's to assign, so anything the reply
        says about ids, who raised a question, or its status is discarded here.
        """
        data = await self._ask(frame_prompt(context, problem, positions))
        return [
            DisputedQuestion.model_validate({
                "question": item.get("question", ""),
                "bears_on": item.get("bears_on", []),
                "proposed_tests": item.get("proposed_tests", []),
                "answerable_by_evidence": item.get("answerable_by_evidence", True),
            })
            for item in data.get("disputed_questions", [])
        ]

    async def investigate(
        self, context: CommitteeContext, problem: str, positions: dict[str, Position]
    ) -> list[Evidence]:
        """Gather reproducible artifacts bearing on the positions before the Committee.

        A member without an execution environment is never asked, and answers with
        nothing if it is: claiming evidence it cannot produce is the one thing this
        phase must not allow. Identity and attribution are stamped by the engine, not
        accepted from the reply.
        """
        if not self.profile.has_execution_environment:
            return []
        data = await self._ask(evidence_prompt(context, problem, positions))
        return [
            Evidence.model_validate({
                **{k: v for k, v in item.items() if k not in ("id", "agent", "round")},
                "agent": self.name,
                "round": context.round,
            })
            for item in data.get("evidence", [])
        ]

    async def draft_note(
        self, context: CommitteeContext, problem: str, report: FinalReport, shared_recommendation: str
    ) -> NoteDraft:
        prompt = note_draft_prompt(context, problem, report, shared_recommendation)
        return NoteDraft.model_validate(await self._ask(prompt))

    async def review_note(
        self, context: CommitteeContext, problem: str, note: ImplementationNote
    ) -> NoteReview:
        return NoteReview(agent=self.name, **(await self._ask(note_review_prompt(context, problem, note))))
