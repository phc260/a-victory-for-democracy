"""Deciding what kind of question is being asked.

The classification chooses the committee, so it is deliberately conservative and
deliberately visible: the result is printed before the Committee sits and can always
be overridden on the command line. It is a reading of the words, not a judgement of
the problem — nothing here consults a model.

The default matters. An unrecognized question is general deliberation, so a question
whose kind is unclear is answered by reasoning models rather than by whichever agent
happens to hold a repository.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from avfd.models import QuestionType

# Signals that the answer turns on what the code actually does — questions that can
# be settled by running something.
ENGINEERING_SIGNALS = (
    r"\bwhich (implementation|patch|refactor|algorithm|fix|branch|commit)\b",
    r"\breproduc(e|ible|ing|tion)\b",
    r"\bregression\b",
    r"\bstack trace\b",
    r"\btraceback\b",
    r"\bfail(s|ing|ed)? (test|assertion|build|ci)\b",
    r"\b(test|tests|test suite) (pass|fail|cover)",
    r"\bbenchmark(s|ed|ing)?\b",
    r"\bprofil(e|er|ing)\b",
    r"\bo\(\s*n\b",
    r"\bfaster|slower|latency|throughput\b",
    r"\bsatisf(y|ies) (the )?(tests|invariants|contract)\b",
    r"\binvariant(s)?\b",
    r"\bmemory leak\b",
    r"\bdeadlock|race condition\b",
    r"\bdiff\b",
    r"\bpull request\b|\bpatch\b",
    r"\bis (this|the) bug\b",
    r"\bcorrect(ly|ness)? (on|for) the (corpus|inputs|data)\b",
)

# Signals that the answer turns on judgement — what should be accepted, who bears
# the risk, what the product is for.
GENERAL_SIGNALS = (
    r"\bshould we\b",
    r"\bpolicy\b",
    r"\bstrategy\b",
    r"\btrade[- ]?off(s)?\b",
    r"\bacceptable\b",
    r"\brisk (appetite|tolerance|level)\b",
    r"\bethic(s|al)\b",
    r"\blegal\b|\bliabilit(y|ies)\b|\bcomplian(ce|t)\b",
    r"\bgovernance\b",
    r"\bproduct\b",
    r"\bcustomer(s)?\b|\buser(s)? expect\b",
    r"\bprivacy\b",
    r"\bwhat level of\b",
    r"\bworth (it|doing)\b",
    r"\bhire|team|process|roadmap\b",
    r"\barchitecture\b|\barchitectural\b",
    r"\blong[- ]term\b",
)


@dataclass(frozen=True)
class Classification:
    question_type: QuestionType
    engineering_signals: list[str]
    general_signals: list[str]
    automatic: bool = True

    @property
    def confident(self) -> bool:
        """One kind of signal clearly outweighs the other."""
        if not self.automatic:
            return True
        strong, weak = sorted((len(self.engineering_signals), len(self.general_signals)), reverse=True)
        return strong >= 2 and strong > weak

    @property
    def rationale(self) -> str:
        if not self.automatic:
            return "Question type given explicitly."
        parts = []
        if self.engineering_signals:
            parts.append("engineering signals: " + ", ".join(sorted(self.engineering_signals)))
        if self.general_signals:
            parts.append("deliberation signals: " + ", ".join(sorted(self.general_signals)))
        if not parts:
            return "No clear signal; general deliberation is the default."
        return "; ".join(parts)


def _hits(text: str, patterns: tuple[str, ...]) -> list[str]:
    found = []
    for pattern in patterns:
        match = re.search(pattern, text, flags=re.IGNORECASE)
        if match:
            found.append(match.group(0).strip().lower())
    return sorted(set(found))


def classify(problem: str) -> Classification:
    """Read a problem statement and say which committee should hear it."""
    engineering = _hits(problem, ENGINEERING_SIGNALS)
    general = _hits(problem, GENERAL_SIGNALS)

    if engineering and general:
        question_type = QuestionType.MIXED
    elif engineering:
        question_type = QuestionType.ENGINEERING
    else:
        # Includes the no-signal case: silence is not evidence of an engineering
        # question, and the default belongs to the reasoning models.
        question_type = QuestionType.GENERAL_DELIBERATION

    return Classification(
        question_type=question_type,
        engineering_signals=engineering,
        general_signals=general,
    )


def stated(question_type: QuestionType) -> Classification:
    """A question type the caller gave outright. No reading of the words is done."""
    return Classification(
        question_type=question_type,
        engineering_signals=[],
        general_signals=[],
        automatic=False,
    )
