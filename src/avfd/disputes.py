"""The docket of disputed questions.

    “The trick is not finding the right answers, it's finding the right questions.”

Between the opening positions and the argument sits a stage that is usually skipped:
working out what the members actually disagree *about*. "Codex prefers A, Claude
prefers B, who wins?" is rarely the real dispute. Underneath it there is normally a
proposition — *does accepting digit-root subsection sequences materially reduce
citation precision?* — which is both more useful than the question that was asked and,
often, answerable.

This module keeps those propositions as numbered objects with a lifecycle, so the
Committee can report what it failed to settle as precisely as what it settled.

Pure and engine-free, like `franchise.py` and `voting.py`: the docket's rules can be
read and tested without running a deliberation.
"""
from __future__ import annotations

from avfd.models import DisputedQuestion, DisputeStatus, Evidence


def normalize(text: str) -> str:
    """Compare questions on their words, not their whitespace or casing."""
    return " ".join(text.split()).casefold().rstrip("?.")


class Docket:
    """The disputed questions before the Committee, numbered and tracked.

    Questions accumulate across rounds. Two members naming the same dispute produce
    one entry with both names against it, rather than two questions that then have to
    be argued separately.
    """

    def __init__(self) -> None:
        self.questions: list[DisputedQuestion] = []
        self._by_text: dict[str, DisputedQuestion] = {}

    def __len__(self) -> int:
        return len(self.questions)

    def __iter__(self):
        return iter(self.questions)

    def by_id(self, question_id: str) -> DisputedQuestion | None:
        return next((q for q in self.questions if q.id == question_id), None)

    @property
    def ids(self) -> list[str]:
        return [q.id for q in self.questions]

    @property
    def live(self) -> list[DisputedQuestion]:
        """Questions still awaiting an answer."""
        return [q for q in self.questions if q.status in (DisputeStatus.OPEN, DisputeStatus.EVIDENCE_OFFERED)]

    @property
    def unresolved(self) -> list[DisputedQuestion]:
        return [q for q in self.questions if not q.settled]

    @property
    def testable(self) -> list[DisputedQuestion]:
        """Live questions an artifact could settle — what the evidence phase is for."""
        return [q for q in self.live if q.answerable_by_evidence]

    def add(self, raised: list[DisputedQuestion], *, member: str, round_no: int) -> list[DisputedQuestion]:
        """Enter one member's questions, merging any the Committee already holds.

        Identifiers and attribution are assigned here, never accepted from the reply:
        a member cannot renumber the docket or put another member's name to a question.
        """
        entered = []
        for question in raised:
            if not question.question.strip():
                continue
            key = normalize(question.question)
            existing = self._by_text.get(key)
            if existing is not None:
                if member not in existing.raised_by:
                    existing.raised_by.append(member)
                existing.bears_on = _merge(existing.bears_on, question.bears_on)
                existing.proposed_tests = _merge(existing.proposed_tests, question.proposed_tests)
                # One member calling a question testable is enough to try.
                existing.answerable_by_evidence |= question.answerable_by_evidence
                continue
            entry = question.model_copy(update={
                "id": f"Q{len(self.questions) + 1}",
                "raised_by": [member],
                "status": DisputeStatus.OPEN,
                "round_raised": round_no,
            })
            self.questions.append(entry)
            self._by_text[key] = entry
            entered.append(entry)
        return entered

    def note_evidence(self, evidence: list[Evidence]) -> None:
        """Record that an artifact has been offered against a question."""
        answered = {e.answers for e in evidence if e.answers}
        for question in self.questions:
            if question.id in answered and question.status is DisputeStatus.OPEN:
                question.status = DisputeStatus.EVIDENCE_OFFERED

    def resolve(self, named: dict[str, list[str]], participating: list[str]) -> list[DisputedQuestion]:
        """Close the questions every participating member agrees are settled.

        Unanimity is required, and counted rather than asserted — the same standard
        the Committee applies to concluding at all. One member cannot close a question
        the others are still arguing.
        """
        if not participating:
            return []
        closed = []
        for question in self.questions:
            if question.settled:
                continue
            if all(question.id in named.get(member, []) for member in participating):
                question.status = DisputeStatus.RESOLVED
                closed.append(question)
        return closed

    def close(self) -> list[DisputedQuestion]:
        """End the case. Whatever is still live is recorded as unresolved, by name."""
        left = self.live
        for question in left:
            question.status = DisputeStatus.UNRESOLVED
        return left

    def snapshot(self) -> list[dict]:
        return [q.model_dump(mode="json") for q in self.questions]


def _merge(existing: list[str], incoming: list[str]) -> list[str]:
    """Union, preserving the order in which things were first said."""
    merged = list(existing)
    for item in incoming:
        if item not in merged:
            merged.append(item)
    return merged
