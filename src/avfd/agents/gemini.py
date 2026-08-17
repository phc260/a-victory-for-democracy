from __future__ import annotations
from avfd.agents.base import Agent
from avfd.agents.cli_common import command_exists, extract_json, run_command
from avfd.agents.prompting import (
    assess_prompt,
    challenge_prompt,
    note_draft_prompt,
    note_review_prompt,
    proposal_prompt,
    revision_prompt,
)
from avfd.models import (
    Assessment,
    Challenge,
    CommitteeContext,
    FinalReport,
    ImplementationNote,
    NoteDraft,
    NoteReview,
    Position,
    Revision,
)


class GeminiAgent(Agent):
    """The third seat.

    Uses the documented non-interactive form `gemini -p <prompt>`. No structured-output
    flag is passed: support varies by version, and extract_json already recovers a JSON
    object from surrounding prose, so the adapter works across releases instead of
    failing on an unrecognized argument.

    Gemini is the member most likely to be absent — install, auth, or quota — so its
    unavailability is treated as an ordinary degraded session, never as an error.
    """
    name = "gemini"
    display_name = "Gemini"

    async def available(self) -> bool:
        return await command_exists("gemini")

    async def _ask(self, prompt: str) -> dict:
        out, _ = await run_command(["gemini", "-p", prompt])
        return extract_json(out)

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

    async def draft_note(
        self, context: CommitteeContext, problem: str, report: FinalReport, shared_recommendation: str
    ) -> NoteDraft:
        prompt = note_draft_prompt(context, problem, report, shared_recommendation)
        return NoteDraft.model_validate(await self._ask(prompt))

    async def review_note(
        self, context: CommitteeContext, problem: str, note: ImplementationNote
    ) -> NoteReview:
        return NoteReview(agent=self.name, **(await self._ask(note_review_prompt(context, problem, note))))
