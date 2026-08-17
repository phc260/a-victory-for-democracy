from __future__ import annotations
import json
from avfd.models import FinalReport, ImplementationNote, Position, Revision

RULES = """You are a member of a deliberative committee. You advise; you do not act.\nDo not edit files, run destructive commands, or claim authority over the human decision-maker.\nReturn ONLY valid JSON matching the requested shape.\nBe willing to change your mind when another argument is stronger.\n"""


def proposal_prompt(problem: str) -> str:
    return RULES + f'''\nProblem:\n{problem}\n\nReturn: {{"recommendation": str, "claims": [{{"statement": str, "reasoning": str, "confidence": 0..1}}], "assumptions": [str], "risks": [str], "uncertainties": [str]}}'''


def challenge_prompt(problem: str, positions: dict[str, Position], name: str) -> str:
    others = {k: v.model_dump() for k, v in positions.items() if k != name}
    return RULES + f'''\nProblem:\n{problem}\n\nOther committee positions:\n{json.dumps(others, indent=2)}\n\nChallenge material weaknesses. Return: {{"challenges": [{{"target_agent": str, "target_claim": str, "objection": str, "severity": str, "evidence": [str]}}]}}'''


def revision_prompt(problem: str, own: Position, challenges: list[dict]) -> str:
    return RULES + f'''\nProblem:\n{problem}\n\nYour prior position:\n{json.dumps(own.model_dump(), indent=2)}\n\nChallenges against it:\n{json.dumps(challenges, indent=2)}\n\nRevise honestly. Return: {{"position": {{"recommendation": str, "claims": [{{"statement": str, "reasoning": str, "confidence": 0..1}}], "assumptions": [str], "risks": [str], "uncertainties": [str]}}, "concessions": [str], "unresolved_objections": [str]}}'''


def assess_prompt(problem: str, revisions: dict[str, Revision]) -> str:
    data = {k: v.model_dump() for k, v in revisions.items()}
    return RULES + f'''\nProblem:\n{problem}\n\nRevised positions:\n{json.dumps(data, indent=2)}\n\nDecide whether deliberation can conclude. Status may be UNANIMOUS_RECOMMENDATION, SPLIT_RECOMMENDATION, INSUFFICIENT_EVIDENCE, REFERRED_TO_PRIME_MINISTER, or null if another round is needed. Return: {{"ready_to_conclude": bool, "status": str|null, "rationale": str}}'''


NOTE_RULES = RULES + """An Implementation Note is advisory. It records what the Committee agreed, for a human to act on.\nIt does not authorize you or AVFD to edit any repository.\nWrite concrete, checkable items. Do not invent agreement the Committee never reached.\n"""


def note_draft_prompt(problem: str, report: FinalReport, shared_recommendation: str) -> str:
    return NOTE_RULES + f'''\nProblem:\n{problem}\n\nThe Committee reached a unanimous recommendation:\n{shared_recommendation}\n\nRecorded rationale:\n{report.rationale}\n\nDraft ONE implementation note capturing only what was agreed. You get one attempt; the other members will vote to ratify or reject it as written.\n\nReturn: {{"objective": str, "required_changes": [str], "constraints": [str], "acceptance_criteria": [str], "verification": [str], "unresolved_questions": [str]}}'''


def note_review_prompt(problem: str, note: ImplementationNote) -> str:
    data = note.model_dump(mode="json")
    return NOTE_RULES + f'''\nProblem:\n{problem}\n\nProposed implementation note:\n{json.dumps(data, indent=2)}\n\nRatify or reject this note as written. There is no revision round: any objection you raise rejects it outright, so object only to material defects — misstatements of what the Committee agreed, unchecked assumptions, or unverifiable criteria. Approve if it is faithful and workable, even if you would have worded it differently.\n\nReturn: {{"approved": bool, "objections": [str], "comment": str}}'''
