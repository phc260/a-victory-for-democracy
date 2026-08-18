# A Victory for Democracy

> “Diplomacy is about surviving until the next century —  
> politics is about surviving until Friday afternoon.”  
> — Sir Humphrey Appleby

**Adversarial multi-agent deliberation for tangled problems.**

**The Committee advises. The Prime Minister decides.**

`avfd` puts a hard problem to several independent AI agents, makes each commit a position
before it can see anyone else's, works out what they actually disagree about, gathers
evidence on those points, and counts the result under a hard round limit. You get a
recommendation with the disagreement still attached — and you remain the decision-maker.

> **Independent opinions first. The right questions second. Evidence third. Decision last.**

Which agents sit depends on what you are asking. A question about risk or architecture goes
to reasoning models; a question about which patch fixes the bug goes to agents that can run
the tests. See [Choosing who deliberates](#choosing-who-deliberates).

- **User's manual:** this file
- **Design rationale:** [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)
- **What changed when:** [CHANGELOG.md](CHANGELOG.md)

---

## Install

```bash
uv sync
```

For development:

```bash
uv sync --extra dev
uv run pytest -q
```

Requires Python 3.11+. The only runtime dependencies are `pydantic`, `typer`, and `rich`;
API providers are reached over the standard library, with no SDK to install.

## Quickstart

```bash
uv run avfd doctor
```

Shows every adapter AVFD knows, what each can do, whether it is configured, and which
committee would sit on each kind of question. Run it first — it tells you whether you have
enough members to deliberate at all.

```bash
uv run avfd consider "Should this desktop app bundle its ML model or download it on first launch?"
```

That is the whole loop: AVFD picks the committee, shows you the roster, deliberates, prints
the outcome, and writes a case record under `.avfd/cases/`.

---

## Setting up the Committee

You need **at least two available members** to deliberate. Members come from two places.

### Coding agents (CLI)

Attached automatically if the command is on your `PATH`. No configuration.

| Member | Command |
| --- | --- |
| Claude Code | `claude` |
| Codex | `codex` |
| Gemini CLI | `gemini` — implemented, not attached by default |

### Reasoning models (API)

Attached when the credential is present in your environment.

| Member | Set | Model override |
| --- | --- | --- |
| Claude (Messages API) | `ANTHROPIC_API_KEY` | `AVFD_ANTHROPIC_MODEL` |
| GPT (Responses API) | `OPENAI_API_KEY` | `AVFD_OPENAI_MODEL` |
| Gemini (API) | `GEMINI_API_KEY` or `GOOGLE_API_KEY` | `AVFD_GEMINI_MODEL` |

```bash
export ANTHROPIC_API_KEY=...
export OPENAI_API_KEY=...
uv run avfd doctor          # both now appear as attached
```

A provider you have no key for is **not attached at all**, rather than attached and
permanently absent — an unconfigured provider is not a missing member and will not make
every session look degraded.

Model identifiers are configuration, not protocol. The defaults may be ahead of or behind
what your account can reach; if a call fails with an unknown-model error, set the matching
`AVFD_*_MODEL` variable.

### Attaching the Gemini CLI

It is written and tested but left out of the default roster while there is no subscription.
To attach it, add `GeminiCliAgent()` to `default_agents()` in [`src/avfd/cli.py`](src/avfd/cli.py).
Nothing else needs to change.

> The Gemini *CLI* and the Gemini *API* are separate members. The CLI has a repository and a
> shell, so it votes on engineering questions; the API has neither, so it votes on questions
> of judgement.

---

## Choosing who deliberates

Membership is decided per question, not per agent.

| `--question-type` | Who sits | Use it for |
| --- | --- | --- |
| `general` | reasoning models (no repository, no shell) | architecture, policy, risk, product tradeoffs, hiring, process |
| `engineering` | agents that can run code | which implementation is correct, which patch fixes it, which is faster, does the bug reproduce |
| `mixed` | both, as a joint committee | a dispute with an engineering part *and* a judgement part |
| `auto` *(default)* | read from the problem statement | anything |

```bash
uv run avfd consider --question-type engineering \
  "Which patch fixes the retry loop, and does the failure reproduce on main?"
```

With `auto`, AVFD reads your wording for signals and prints what it concluded before the
Committee sits:

```text
Question type: ENGINEERING
engineering signals: which patch, failing test
```

It is a heuristic over words, not a judgement of your problem. **When it finds nothing
conclusive it chooses `general`** — the benefit of the doubt goes to the reasoning models.
If it picks the wrong room, say so with `--question-type`; nothing else changes.

Because `auto` needs the problem text but the roster is shown *before* you write one, you
will see a provisional committee first and a confirmed one after:

```text
Committee in session — GENERAL_DELIBERATION
Provisional — membership is confirmed once the problem has been read.
...
Committee convened — ENGINEERING
```

---

## Writing the problem

Tangled problems need paragraphs, and a shell argument is a poor place to type them. Four
ways in; the first match wins:

```bash
uv run avfd consider "a short problem"        # 1. directly
uv run avfd consider --file problem.md        # 2. from a file ('-' reads stdin)
cat problem.md | uv run avfd consider         # 3. piped
uv run avfd consider --gui                    # 4. in the composer
```

Running `uv run avfd consider` with no argument on an interactive terminal opens the
composer too. `Ctrl+Enter` submits, `Esc` cancels, and cancelling convenes nothing. A
problem given alongside `--gui` seeds the composer rather than being discarded, so you can
start a thought in the shell and finish it in the editor.

The composer is a local page served by the standard library and opened in your browser — no
desktop toolkit, no system packages. It binds loopback only, on an ephemeral port, with a
single-use random token, and shuts down the moment you submit or cancel. Since it is just a
URL it works over SSH: forward the port, or open the printed address yourself.

**What to write.** The Committee does better with the decision you face, the constraints
that are not negotiable, and what you have already ruled out, than with a one-line question.

---

## Reading the output

### The roster

```text
      Committee in session — MIXED
┌──────────────────┬──────────────────────┬───────────────┐
│ Committee member │ Chamber              │ Status        │
├──────────────────┼──────────────────────┼───────────────┤
│ ● GPT            │ General deliberation │ Participating │
│ ● Claude         │ General deliberation │ Participating │
│ ● Codex          │ Engineering          │ Participating │
│ ○ Claude Code    │ Engineering          │ Unavailable   │
└──────────────────┴──────────────────────┴───────────────┘
Attendance: 3/4
```

- **●  Participating** — voting on this case.
- **○  Unavailable** — entitled to vote, but absent. An empty seat; the session is marked
  `DEGRADED` and agreement among those present is never reported as agreement of the full
  Committee.
- **·  Not seated** — attached, but this kind of question does not enfranchise it. Shown
  with the reason. This is *not* an empty seat and does not degrade anything.

Two banners are worth stopping for:

| Banner | Meaning |
| --- | --- |
| `COMMITTEE STATUS: DEGRADED` | a member that should be here is missing |
| `COMMITTEE STATUS: FALLBACK MEMBERSHIP` | the preferred committee for this question could not be formed, so the other chamber was seated to make up the numbers. The answer is worth less. Fix it by configuring more members of the right kind. |

### The outcome

| Status | Meaning |
| --- | --- |
| `UNANIMOUS_RECOMMENDATION` | every participating member agreed |
| `MAJORITY_RECOMMENDATION_WITH_DISSENT` | a group carried the room; the dissent is reported in full |
| `SPLIT_RECOMMENDATION` | no group carried the room |
| `INSUFFICIENT_EVIDENCE` | the members judged they could not decide |
| `REFERRED_TO_PRIME_MINISTER` | no procedural conclusion within the round limit — it is yours to settle |

Status is **counted** from the members' final recommendations, not asked for, so a dissent
cannot be reported away. A dissenting member's recommendation and its unresolved objections
are printed alongside the majority. Disagreement is an output, not a failure.

### Disputed questions

Often the most useful thing AVFD gives you is not the recommendation but this: the
propositions underneath your question that the members actually disagreed about.

```text
Disputed questions:
✓ Q1 Does accepting digit-root subsection sequences reduce citation precision?
  resolved
○ Q2 What level of citation risk is acceptable in a legal-answering system?
  unresolved

1 of 2 disputed questions were not settled by this deliberation.
```

A question is marked **resolved** only when *every* participating member says it is settled
— one member cannot close a question the others are still arguing. Everything else is
reported as unresolved, by name. If AVFD could not answer something important, it says so
rather than burying it in a confident-sounding recommendation.

`Q2` above is the interesting case: no benchmark can settle what risk is acceptable. AVFD
marks such questions as not answerable by evidence, leaves them out of the evidence phase,
and hands them to you — which is where a judgement call belongs.

### Positions changed

```text
Positions changed:
- Codex (round 2): Bundle the model → Download on first launch
  confidence 0.85 → 0.6 (decreased)
  the corpus measurement contradicted my precision assumption
  prompted by E3
```

Whether a member actually moved is computed by comparing its positions, not taken from what
it says about itself. Changing your mind under evidence is deliberation working, and it is
reported as a result rather than as an inconsistency.

Every member's **opening position** — committed before it could see any other — is kept
verbatim in the case record, so you can read a final recommendation against what its author
thought before the argument started.

### Evidence

On engineering and mixed cases, members that can run things report what they found, and it
is printed with the outcome:

```text
Evidence on the record:
- E1 · test-result · Codex (round 1, supports)
  the suite passes on the corpus
  $ uv run pytest tests/test_parser.py -q
  bears on codex-r0-c2 answers Q1
- E3 · corpus-measurement · Claude Code (round 1, undercuts)
  3.1% of citations lose their trailing pin
  $ python scripts/measure_citations.py corpus/
  bears on gpt-r0-c1 answers Q1
```

Each artifact says which way it cuts, and arrives fastened to what it bears on: the claim
identifiers it tests (`codex-r0-c2` is Codex's second claim from its opening position) and
the disputed question it was gathered to answer. Where a command is shown, you can re-run it
yourself. That is the point: a finding nobody can reproduce carries no more weight for
having come from an agent that could have reproduced it.

### Confidence and unfalsifiable claims

```text
Stated confidence behind this recommendation: 0.78 (the members' own average, not a probability)

2 claim(s) were advanced with no stated way to refute them.
```

Every member is asked, for each claim, what result would make it withdraw the claim. Those
that cannot answer are counted. It is not an error — a member is entitled to hold a
position it cannot say how to test — but you are entitled to know how much of the
recommendation rests on claims of that kind.

### The case record

```text
.avfd/cases/<case-id>/
├── case.json                  # problem, question type, roster, decision rule
├── opening-positions.json     # what each member thought before it heard anyone, with digests
├── round-01/
│   ├── proposals.json
│   ├── disputes.json          # the docket of disputed questions
│   ├── evidence.json
│   ├── challenges.json
│   ├── revisions.json
│   ├── position-changes.json  # who moved, which way, and why
│   └── assessments.json
├── report.json                # outcome, tally, docket, changes, and full evidence record
├── implementation-note.json   # if a note was attempted
├── implementation-note.md     # only if the note was ratified
└── outcome.html               # the whole deliberation, for the browser
```

`opening-positions.json` carries a SHA-256 digest of each sealed position, taken the moment
it was committed. `report.json` reports `opening_intact: false` if one no longer matches.

`outcome.html` is written after every case and its path is printed. Open it when the
terminal output is long — it shows who agreed, who dissented, what was left unsettled, and
who changed their mind.

Use `--root` to put case records somewhere other than the current directory.

---

## Implementation Notes

Turn a concluded case into a written brief for whoever will do the work:

```bash
uv run avfd implementation-note 20260817T022122Z
```

The procedure is deliberately narrow:

- **Only unanimous cases are eligible.** A split, inconclusive, or referred case is refused
  — those are yours to resolve, not the Committee's to write up.
- **Unanimity is verified, not trusted.** A case labelled unanimous whose members actually
  recorded different recommendations is rejected as false unanimity.
- **One draft, one vote.** The first participating member drafts; every participating member
  votes once. Any objection rejects it, and there is no revision loop — you get the
  objections and resolve them yourself.
- **JSON is canonical.** The Markdown is rendered deterministically from
  `implementation-note.json`.

A note carries an objective, required changes, constraints, acceptance criteria,
verification steps, unresolved questions, and provenance identifying the case, its question
type, the drafter, and the ratifying members.

A note is advisory. It records what the Committee agreed so a human can act on it; it never
authorizes AVFD to modify a repository.

---

## Command reference

### `avfd doctor`

| Option | Default | Meaning |
| --- | --- | --- |
| `--question-type`, `-q` | `auto` | show the committee for one question type; `auto` shows all three |

### `avfd consider`

| Option | Default | Meaning |
| --- | --- | --- |
| `[problem]` | — | the problem, as an argument |
| `--file`, `-f` | — | read the problem from a file; `-` reads stdin |
| `--gui`, `-g` | off | compose in a browser window, and open the outcome page after |
| `--question-type`, `-q` | `auto` | `general`, `engineering`, `mixed`, or `auto` |
| `--max-rounds` | `3` | hard deliberation limit (1–10) |
| `--root` | cwd | where `.avfd/cases/` is written |

### `avfd implementation-note <case-id>`

| Option | Default | Meaning |
| --- | --- | --- |
| `--root` | cwd | where to find the case |

Exit codes: `0` ratified, `1` rejected by the Committee, `2` refused (ineligible, unknown,
or falsely unanimous case).

---

## Troubleshooting

**`Committee quorum not met: 1/2 participating`**
Fewer than two members are available. Run `avfd doctor` to see who is attached and why the
others are not. Either install a missing CLI, set an API key, or lower the bar in
`default_agents()` — but a one-member committee is not a committee.

**`COMMITTEE STATUS: FALLBACK MEMBERSHIP` on every general question**
You have coding agents but no reasoning models. Set `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`,
or `GEMINI_API_KEY` and the right chamber will sit.

**A member is attached but always unavailable**
Only CLI members can be in this state — the command is not on your `PATH`. An API member's
credential decides both questions at once, so it is either attached and available or not
attached at all; `doctor` shows which. A bad key surfaces later, as an error from the
provider during the case.

**`Agent did not return valid JSON`**
An adapter's provider answered with prose. AVFD already recovers a JSON object embedded in
surrounding text; a persistent failure usually means the model is refusing the prompt or the
configured model id is wrong.

**A case takes a long time**
Members are polled in parallel, but each CLI invocation has a 600-second ceiling and each API
call 300 seconds — per phase, per round. A round is five phases, so three rounds is a lot of
model time. Lower `--max-rounds` for a quicker read.

**A member died mid-case**
Deliberation continues without it, provided quorum survives; it is moved to *unavailable*
and the session is reported as degraded. A member that fails only to *frame* or to *gather
evidence* keeps its seat — naming no dispute and producing no evidence are both normal
outcomes.

**Every disputed question comes back unresolved**
A question closes only when every participating member names it settled. One member that
never lists a question keeps it open, which is the intended behaviour but does mean a
committee whose members are inconsistent about this reports more open questions than it
really left. Read the docket rather than the count.

---

## How it works

```text
problem
  ↓
classify the question (or take the stated type)
  ↓
seat the committee for that question type
  ↓
opening positions              (parallel, SEALED — no member sees another's first)
  ↓
framing                        (parallel — what do we actually disagree about?)
  ↓
evidence                       (parallel — only members that can run things)
  ↓
cross-examination              (parallel — everyone sees the docket and the evidence)
  ↓
revision                       (parallel — changing your mind is legitimate)
  ↓
assessment                     (which questions are settled? can we conclude?)
  ↓
conclude, or repeat with docket and evidence carried forward (max 3 rounds)
```

The opening phase is sealed structurally, not by instruction: the call that asks for a
position takes no other positions, and the ledger holding the answers refuses to be read
until every member has committed one. This is what stops the members from converging on
whoever answered first — and what makes a later change of mind meaningful.

The Committee must unanimously agree that deliberation can conclude *and* agree on the
terminal status. Otherwise it runs to the limit and refers the matter to you. Individual
disputed questions close on the same standard: every participating member, or not at all.

For why membership works this way, what each member is told, and the constitutional
principles behind the design, see [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

---

## A note on democracy

> “The trick is not finding the right answers, it's finding the right questions.”

The software does not claim that consensus equals truth. It makes disagreement explicit,
keeps a record of what was argued and what was shown, names what it could not settle, and
prevents deliberation from continuing indefinitely.

If the Committee remains divided, the matter is referred to the Prime Minister.

A victory for democracy.
