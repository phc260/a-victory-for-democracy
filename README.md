# A Victory for Democracy

> “Oh, what a tangled web we weave,  
> When first we practise to deceive!”  
> — Sir Walter Scott

**Adversarial multi-agent deliberation for tangled problems.**

**The Committee advises. The Prime Minister decides.**

A Victory for Democracy (`avfd`) convenes independent AI agents, asks each to form a position, forces them to challenge one another, gives them a chance to revise, and repeats the process under a hard deliberation limit. It does not turn an AI committee into the final authority: the human remains the decision-maker.

## v0.1.0 — Committee Room

The initial committee contains two adapters:

- Claude Code CLI (`claude`)
- Codex CLI (`codex`)

Both must be available to meet the default quorum of two. The architecture is model-agnostic so additional members can be added later without changing the committee protocol.

### Constitutional principles

1. **The matter must eventually be concluded.** Deliberation has a hard round limit (three by default). If the Committee cannot achieve a common procedural conclusion, the matter is referred to the Prime Minister.
2. **The Committee shall avoid unintended consequences.** AVFD v0.1.0 is advisory and read-only by design. The engine contains no implementation or repository-editing path.

## Installation

```bash
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\\Scripts\\activate
pip install -e .
```

For development:

```bash
pip install -e '.[dev]'
pytest -q
```

## Usage

Check quorum:

```bash
avfd doctor
```

Convene the Committee:

```bash
avfd consider "Should this desktop application bundle its ML model or download it on first launch?"
```

Every case is persisted under:

```text
.avfd/cases/<case-id>/
├── case.json
├── round-01/
│   ├── proposals.json
│   ├── challenges.json
│   ├── revisions.json
│   └── assessments.json
└── report.json
```

## Protocol

```text
problem
  ↓
independent proposals (parallel)
  ↓
cross-examination (parallel)
  ↓
revision (parallel)
  ↓
committee assessment
  ↓
conclude or repeat (maximum 3 rounds)
```

Terminal outcomes are:

- `UNANIMOUS_RECOMMENDATION`
- `SPLIT_RECOMMENDATION`
- `INSUFFICIENT_EVIDENCE`
- `REFERRED_TO_PRIME_MINISTER`

The Committee must unanimously agree that deliberation can conclude and agree on the terminal status. Otherwise it continues until the hard limit and refers the matter upward.

## Current CLI integration

`ClaudeAgent` invokes Claude Code in non-interactive print mode. `CodexAgent` invokes `codex exec --ephemeral`; Codex's documented default for `exec` is a read-only sandbox. The adapters deliberately expect JSON-only answers from the agents and validate them with Pydantic.

AVFD does not require Gemini, Antigravity, or any third provider in v0.1.0.

## A note on democracy

The software does not claim that consensus equals truth. It merely makes disagreement explicit, preserves a transcript of the argument, and prevents deliberation from continuing indefinitely.

If the Committee remains divided, the matter is referred to the Prime Minister.

A victory for democracy.
