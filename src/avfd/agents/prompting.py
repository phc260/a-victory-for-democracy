from __future__ import annotations
import json
from avfd.models import Position, Revision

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
