# A Victory for Democracy

> “Diplomacy is about surviving until the next century —  
> politics is about surviving until Friday afternoon.”  
> — Sir Humphrey Appleby

**Adversarial multi-agent deliberation for tangled problems.**

**The Committee advises. The Prime Minister decides.**

**Open Government: everything the Committee did is on the record — including what it failed
to do.**

`avfd` puts a hard problem to several independent AI agents, makes each commit a position
before it can see anyone else's, works out what they actually disagree about, gathers
evidence on those points, and counts the result under a hard round limit. You get a
recommendation with the disagreement still attached — and you remain the decision-maker.

> **Independent opinions first. The right questions second. Evidence third. Decision last.**

Which agents sit depends on what you are asking, and on who is appointed to sit. A question
about risk or architecture goes to reasoning models; a question about which patch fixes the
bug goes to agents that can run the tests — but capability alone seats nobody, and an agent
that holds no seat can still be summoned to give evidence. See
[Choosing who deliberates](#choosing-who-deliberates) and
[Who may sit, and who does](#who-may-sit-and-who-does).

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

Shows every adapter AVFD knows, what each can do, whether it is attached (and what is
missing if not), whether policy lets it hold a seat, and which committee would sit on each
kind of question. Run it first — it tells you who is actually available to deliberate, and
who is only available to give evidence.

```bash
uv run avfd consider "Should this desktop app bundle its ML model or download it on first launch?"
```

That is the whole loop: AVFD picks the committee, shows you the roster, deliberates, prints
the outcome, and writes a case record under `.avfd/cases/`.

---

## Setting up the Committee

Members come from two places. A member is **attached** when this machine can actually reach
it: the command is installed, or the credential is set. Everything else follows from that —
you do not tell AVFD who exists.

### Members reached by a local command

Attached automatically if the command is on your `PATH`. No configuration.

| Member | Command | Chamber | Id |
| --- | --- | --- | --- |
| Claude (ant CLI) | `ant` — see below | general deliberation | `ant` |
| Claude Code | `claude` | engineering | `claude` |
| Codex | `codex` | engineering | `codex` |
| Gemini CLI | `gemini` | engineering | `gemini-cli` |

The `ant` member is Claude with no repository and no shell, so it sits in the general
chamber — useful where your entitlement is a subscription rather than separately billed API
access. Claude Code is the same provider *with* a harness, which is why the two sit in
different chambers and never stand in for each other.

`ant` is the CLI for the Claude Developer Platform, so AVFD talks to it the way it would
talk to the API — one user message, a model, a token ceiling:

```bash
ant messages create --model claude-opus-5 --max-tokens 8192 \
    --message '{"role": "user", "content": "..."}'
```

> **It bills the Anthropic API.** A Claude subscription does not cover it. If `doctor` shows
> it attached but every sitting fails with *"Your credit balance is too low"*, that is
> billing rather than configuration — the CLI is installed, authenticated, and reaching the
> API correctly. `ant auth status` shows who you are logged in as.

It also installs into the Go bin directory, which is on an interactive shell's `PATH` and
often not on a script's. Point AVFD at it directly if `doctor` says *not installed* while
your terminal disagrees.

**`ant` is identified before it is attached.** Apache Ant, the Java build tool, has carried
that executable name since 2000, and a Committee member that answers every prompt with a
usage message is worse than no member at all. AVFD asks the command what it is and attaches
only what identifies itself as an Anthropic client. `doctor` reports which of four states
you are in:

| Standing | Meaning |
| --- | --- |
| `yes` | an Anthropic CLI, attached |
| `Apache Ant (not a Claude provider)` | the build tool is on your `PATH` under this name; point AVFD elsewhere with `AVFD_ANT_COMMAND` |
| `unrecognized command named ant` | something is there, and it did not identify itself; not attached |
| `not installed` | nothing on the `PATH` |

Three environment variables configure it:

```bash
export AVFD_ANT_COMMAND="$(go env GOPATH)/bin/ant"   # or just `ant`, if it is on your PATH
export AVFD_ANT_MODEL=claude-opus-5                  # model ids are configuration, not protocol
export AVFD_ANT_MAX_TOKENS=8192
```

### Reasoning models (API)

Attached when the credential is present in your environment.

| Member | Set | Model override | Id |
| --- | --- | --- | --- |
| Claude (Messages API) | `ANTHROPIC_API_KEY` | `AVFD_ANTHROPIC_MODEL` | `claude-api` |
| GPT (Responses API) | `OPENAI_API_KEY` | `AVFD_OPENAI_MODEL` | `gpt` |
| Gemini (API) | `GEMINI_API_KEY` or `GOOGLE_API_KEY` | `AVFD_GEMINI_MODEL` | `gemini` |

```bash
export ANTHROPIC_API_KEY=...
export OPENAI_API_KEY=...
uv run avfd doctor          # both now appear as attached
```

A provider you cannot reach — no key, or no command installed — is **not attached at all**,
rather than attached and permanently absent. It is a capability this deployment does not
have, not a configuration error: nothing fails at startup, `doctor` reports it plainly, and
no session is marked degraded for want of a member you never had. `avfd doctor` says which
is missing, `not installed` or `no credential`.

**Nothing requires an OpenAI key, or any other particular provider.** AVFD sits with whoever
is actually there.

Model identifiers are configuration, not protocol. The defaults may be ahead of or behind
what your account can reach; if a call fails with an unknown-model error, set the matching
`AVFD_*_MODEL` variable.

> The Gemini *CLI* and the Gemini *API* are separate members. The CLI has a repository and a
> shell, so it votes on engineering questions; the API has neither, so it votes on questions
> of judgement. The same is true of `ant` and Claude Code.

### Insisting on a member

By default nothing is compulsory. If a particular member must be in the room, name it and a
case that cannot seat it stops rather than proceeding quietly without it:

```bash
export AVFD_REQUIRED_MEMBERS=ant,codex     # member ids, from the tables above
```

`--quorum N` does the same for size: it refuses to sit with fewer than `N` participating
members. The default is 1.

---

## Choosing who deliberates

Membership is decided per question, not per agent.

| `--question-type` | Who sits | Use it for |
| --- | --- | --- |
| `general` | reasoning models (no repository, no shell) | architecture, policy, risk, product tradeoffs, hiring, process |
| `engineering` | agents that can run code | which implementation is correct, which patch fixes it, which is faster, does the bug reproduce |
| `mixed` | both, as a joint committee | a dispute with an engineering part *and* a judgement part |
| `auto` *(default)* | read from the problem statement | anything |

The committee is whoever your deployment has, filtered by the question **and** by who is
appointed to sit. With `ant`, Claude Code, and Codex attached under the default policy:

```text
Broad design or risk question   →  Claude (ant CLI)
Pure engineering dispute        →  Codex          · witness: Claude Code
Mixed question                  →  Claude (ant CLI) + Codex   · witness: Claude Code
```

Nobody is added to round out a number. The first two are rooms of one, and say so.

---

## Who may sit, and who does

> **Capability determines who may serve. Policy determines who does serve.**

Being able to answer a question is not a right to vote on it. Selection runs in two stages:

```text
question → capability matching → eligible candidates
         → appointment policy  → the actual Committee
```

Three standings are kept apart, and one agent may hold more than one:

| Standing | May | Votes |
| --- | --- | --- |
| **Committee Member** | open under seal, frame disputed questions, challenge, revise, vote | yes |
| **Witness** | inspect the repository, reproduce a bug, run tests, benchmark, produce a diff, explain code it wrote | no |
| **Executor** | carry the decision out afterwards — named in the Implementation Note, never invoked by AVFD | no |

**Claude Code is a witness and executor by default, not a member.** Two reasons, neither of
them about what it can do: its context is wanted for the implementation work rather than for
the argument about it, and an agent that wrote the code under review is the wrong agent to
vote on whether the code is right. It is still summoned every round of an engineering or
mixed case, sees the disputed questions, and its evidence enters the record in full — it
simply does not vote on what it found.

**Available is not attending.** A witness costs real time and context to call, so nothing is
invoked until it is actually summoned — by you (`--summon claude`), by the Committee (a
member names it in its assessment, and the engine checks the name against the witnesses
already available to the case), or by a policy that authorises automatic attendance. An
ordinary proceeding spends nobody's context but the Committee's.

    The Committee may summon the Civil Service. The Civil Service is not required to
    attend every meeting.

A summoned witness answers through the docket: a member raises what it wants established as
a disputed question, and every attending witness sees the docket each round and answers with
artifacts. No witness is summoned on a question of judgement — nothing there is settled by
running something, and a harness summoned to answer it would smuggle back in exactly the
influence the chambers keep out.

### Who implements

> Committee membership and execution are separate appointments.

The executor is chosen from every agent present that can author a patch — whether it sat,
testified, or did neither:

```text
executor-capable agents present
        ↓
prefer one that did not vote on this recommendation
        ↓
suggested executor
```

A member is not preferred, since an agent should not implement its own recommendation while
somebody else could. Nor does Committee service disqualify it: where every capable agent
also voted, the nomination stands and is flagged — in the terminal and in the note — as
wanting the Prime Minister's approval. It is never silently dropped and never silently made.

So Claude Code is normally witness **and** executor; appointed to a seat for some case, it
gives up the automatic nomination but not its eligibility.

### The Prime Minister's levers

```bash
uv run avfd consider "..." --allow-member claude    # appoint an agent policy would not seat
uv run avfd consider "..." --recuse codex           # withdraw a seat for this case
uv run avfd consider "..." --summon claude          # call a witness to attend
uv run avfd consider "..." --allow-fallback         # authorise the other chamber to sit
```

`--allow-member` is the override: no exclusion is permanent, and none is a property of the
agent. `--recuse` is the other direction — the conflict-of-interest lever, for a member that
should give evidence on this case but not judge it. On an engineering or mixed question, a
recused or unappointed agent with an execution environment becomes a witness; nothing is
lost but the vote.

Standing policy lives in `DEFAULT_POLICY` in [`src/avfd/cli.py`](src/avfd/cli.py), which is
also where a future budget would go:

```python
CommitteePolicy(
    excluded_members={"claude": "reserved for implementation work..."},
    allowed_members=frozenset(),
    # A ceiling the policy may lower and never raise. `max_witness_calls=None` is
    # unbounded; `0` is a real limit meaning no witness may be called.
    limits=DeliberationLimits(max_rounds=3, max_witness_calls=None),
    token_budget=None,    # recorded in the case file, NOT enforced yet
)
```

`avfd doctor` shows each agent's capabilities and its standing side by side.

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
                              Committee roster — MIXED
┏━━━━━━━━━━━━━━━━━━━━┳━━━━━━━━━━━━━━━━━━━━━━┳━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┓
┃ Committee member   ┃ Chamber              ┃ Status                                     ┃
┡━━━━━━━━━━━━━━━━━━━━╇━━━━━━━━━━━━━━━━━━━━━━╇━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┩
│ ● Claude (ant CLI) │ General deliberation │ Participating                              │
│ ● Codex            │ Engineering          │ Participating                              │
│ ◇ Claude Code      │ Engineering          │ Witness (non-voting) — reserved for        │
│                    │                      │ implementation work, and would be judging  │
│                    │                      │ code it may have written; summoned as a    │
│                    │                      │ witness rather than seated                 │
└────────────────────┴──────────────────────┴────────────────────────────────────────────┘
Mixed question: a joint committee. The engineering chamber answers what the code does; the
general chamber answers what should be accepted.
Witnesses the Committee may summon: Claude Code — evidence only, no vote.
Suggested executor: Claude Code — carries the decision out.
Attendance: 2/2
Joint committee: General deliberation: 1, Engineering: 1
```

- **●  Participating** — voting on this case.
- **○  Unavailable** — entitled to vote, but absent. An empty seat; the session is marked
  `DEGRADED` and agreement among those present is never reported as agreement of the full
  Committee. In practice you see this when a member dies mid-case, since an unreachable
  provider is never attached in the first place.
- **·  Not seated** — attached, but this kind of question does not enfranchise it. Shown
  with the reason. This is *not* an empty seat and does not degrade anything.
- **◇  Witness** — attached, holds no seat, and may be summoned for evidence. Not a member,
  not counted towards quorum, and never in the tally.

Three banners are worth stopping for:

| Banner | Meaning |
| --- | --- |
| `COMMITTEE STATUS: DEGRADED` | a member that should be here is missing |
| `COMMITTEE STATUS: FALLBACK MEMBERSHIP` | the preferred committee for this question could not be formed, so the other chamber was seated to make up the numbers. The answer is worth less. Fix it by configuring more members of the right kind. |
| `COMMITTEE STATUS: SOLE MEMBER` | one member sat. Legitimate — a question may enfranchise exactly one of the members you have — but nobody cross-examined it, so what you have is advice rather than a finding of a Committee. It concludes `REFERRED_TO_PRIME_MINISTER`. |

A room of one is not padded out. AVFD will not seat a member the question does not
enfranchise merely to make the Committee a more comfortable size.

### The outcome

| Status | Meaning |
| --- | --- |
| `UNANIMOUS_RECOMMENDATION` | every participating member voted for one motion |
| `MAJORITY_RECOMMENDATION_WITH_DISSENT` | a group carried the room; the dissent is reported in full |
| `SPLIT_RECOMMENDATION` | no group carried the room |
| `INSUFFICIENT_EVIDENCE` | the members judged they could not decide |
| `REFERRED_TO_PRIME_MINISTER` | no procedural conclusion within the round limit, **or** one member sat and there was nobody to agree with it — it is yours to settle |

### Motions

Members vote on **motions**, not on prose. Two members who want the same thing in different
words are one bloc, and their reasoning is kept beside the vote rather than mixed into it:

```text
Motions before the Committee:
✓ M1 Adopt generic marker-class validation
  supported by Claude (ant CLI), Codex
  M2 Keep the per-subclass validators
  supported by —
```

Identity comes from the register, and matching is textual and deterministic — AVFD never
asks a model whether two recommendations mean the same thing, because a tally that depends
on a judgement nobody voted on cannot be reproduced from the record. A member may instead
`abstain` or hold the evidence `insufficient-evidence`; neither votes for a motion, and
neither counts towards one carrying.

### The round limit

`--max-rounds` (3 by default) is enforced by the engine, not requested in a prompt. No reply
insisting that further deliberation is required adds a round. When the limit arrives the
disposition is deterministic:

```text
a motion carried   →  that recommendation, with its surviving dissent
nothing carried    →  unresolved, referred to the Prime Minister
```

Either way the record is marked `Concluded at the round limit`, and the unresolved questions
and claims survive into it.

Status is **counted** from the members' final votes, not asked for, so a dissent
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

Evidence comes from seated members that can run things **and** from witnesses, on identical
terms — the record attributes each artifact to whoever produced it, and a witness's evidence
is weighed like anyone else's. Only the vote afterwards is different.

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
├── case.json                  # problem, question type, roster, witnesses, policy, limits,
│                              # as the Committee was convened; never rewritten
├── membership.json            # who is on the Committee *now*, and every seating, summons,
│                              # and withdrawal that got it there — written as it happens
├── opening-positions.json     # what each member thought before it heard anyone, with digests
├── round-01/
│   ├── proposals.json
│   ├── disputes.json          # the docket of disputed questions
│   ├── evidence.json
│   ├── motions.json           # what the Committee is voting on, numbered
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

`membership.json` is the one file written *during* a sitting rather than at the end of one.
If a member's adapter fails and the Committee loses quorum, there is no report — so this is
where to look: it names who left, in which round and phase, what the adapter raised, and
when. The terminal says the same thing and prints the case directory:

```text
Committee quorum lost during deliberation (codex failed during revision: RuntimeError:
Command timed out: codex): 1/2 remaining
The proceeding stopped here. Record: /path/.avfd/cases/<case-id> (see membership.json for
who left, when, and why)
```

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
type, the drafter, the ratifying members, any witness that gave evidence without voting,
and a suggested executor — an agent present and able to author a patch, preferring one that
did not vote on the recommendation. Where every candidate also voted, the nomination stands
with a warning that it wants your approval. Only members ratify; a witness gave evidence and
does not vote on the note either.

A note is advisory. It records what the Committee agreed so a human can act on it; it never
authorizes AVFD to modify a repository.

---

## Command reference

### `avfd doctor`

| Option | Default | Meaning |
| --- | --- | --- |
| `--question-type`, `-q` | `auto` | show the committee for one question type; `auto` shows all three |
| `--quorum` | `1` | smallest committee that may sit |
| `--allow-member` | — | preview the roster with an agent policy would not seat; repeatable |

### `avfd consider`

| Option | Default | Meaning |
| --- | --- | --- |
| `[problem]` | — | the problem, as an argument |
| `--file`, `-f` | — | read the problem from a file; `-` reads stdin |
| `--gui`, `-g` | off | compose in a browser window, and open the outcome page after |
| `--question-type`, `-q` | `auto` | `general`, `engineering`, `mixed`, or `auto` |
| `--max-rounds` | `3` | hard deliberation limit (1–10) |
| `--quorum` | `1` | smallest committee that may sit |
| `--allow-member` | — | appoint an agent standing policy would not seat; repeatable |
| `--recuse` | — | withdraw a member's seat for this case; it may still give evidence; repeatable |
| `--summon` | — | call a witness to attend from the opening round; repeatable |
| `--allow-fallback` | off | authorise the other chamber to sit if the right one cannot reach quorum |
| `--root` | cwd | where `.avfd/cases/` is written |

### `avfd implementation-note <case-id>`

| Option | Default | Meaning |
| --- | --- | --- |
| `--root` | cwd | where to find the case |

Exit codes: `0` ratified, `1` rejected by the Committee, `2` refused (ineligible, unknown,
or falsely unanimous case).

---

## Troubleshooting

**`Committee quorum not met: 0/1 participating`**
Nobody is available. Run `avfd doctor` to see who is attached and why the others are not,
then install a missing CLI or set an API key. If you raised `--quorum`, this is the bar you
asked for.

**`COMMITTEE STATUS: SOLE MEMBER` on an engineering question**
Your only appointed engineering member is sitting alone — likely because the implementation
agent is a witness by default. That is working as intended, and the outcome is reported as
advice referred to you. If a second voice is worth the tokens for this case, appoint it:
`--allow-member claude`.

**`No Committee could be formed for a GENERAL_DELIBERATION question`**
You have coding agents but no reasoning models, and seating the wrong chamber is not
automatic. Install the `ant` CLI, or set `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, or
`GEMINI_API_KEY`, and the right chamber will sit. To proceed anyway with the members you
have — accepting that this is not the preferred committee for the question — pass
`--allow-fallback`, which is recorded prominently in the case.

**A witness gave no evidence**
Check whether it was actually summoned. Availability is not attendance: `Witnesses
available` means nothing was invoked, `Witnesses summoned` means it was. Call one with
`--summon`.

**A member is attached but shows as unavailable**
Rare now: attachment already asks whether this machine can reach the provider, so a CLI that
is not installed and an API with no credential are simply not attached, and `doctor` says
which. What remains is a member that dies mid-case — it moves to *unavailable* and the
session is reported as degraded. A bad key surfaces the same way, as an error from the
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
match capability → eligible candidates
  ↓
apply appointment policy → the committee, and the witnesses it may summon
  ↓
opening positions              (parallel, SEALED — no member sees another's first)
  ↓
framing                        (parallel — what do we actually disagree about?)
  ↓
evidence                       (parallel — members and witnesses that can run things)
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

## Open Government

> “You can be open, or you can have government.” — the Civil Service position, *Yes, Minister*

The joke works because openness is usually discretionary: someone decides, after the fact,
how much of what happened to write down. AVFD's answer is to make it mechanical instead. The
record is not a summary of the deliberation produced afterwards by whoever came out ahead —
it is the deliberation, written as it happened, including every part of it that reflects
badly on the result.

What that commits the machinery to, and what enforces it:

| The record must say | Enforced by |
| --- | --- |
| who sat, who did not, and *why* not — question, policy, or absence | `excluded_members` reasons, `franchise_note`, the policy in `case.json` |
| what each member thought before it heard anyone | `opening-positions.json`, digested at the moment of sealing; `opening_intact` if a digest stops matching |
| who moved, which way, and what moved them | `position_changes`, computed by comparing positions rather than asked for |
| what the artifacts were, who produced them, and how to re-run them | `Evidence.command`, with `id`, `agent`, and `round` stamped by the engine, never accepted from the reply |
| evidence that cuts against the member who brought it | `stance: undercuts`, submitted and counted like any other |
| what the Committee failed to settle | unresolved questions reported by name, never dropped |
| the dissent, in the dissenter's own words | `dissenting_recommendations` and `dissent_objections`, verbatim |
| claims nobody could say how to refute | `unfalsifiable_claims`, counted rather than suppressed |
| when the room was not the right room, or was a room of one | `FALLBACK MEMBERSHIP`, `DEGRADED`, `SOLE MEMBER` — in the terminal, on the page, and in the prompt handed to the member writing under it |
| a limit that was declared but not applied | `token_budget_enforced: false`, stated in as many words |
| why a sitting stopped without reaching a report | `membership.json`, flushed on every membership change, and the failing exception carried in the `QuorumError` |

Two habits follow from this, and both are in the tests. Anything an agent wrote is escaped
before printing, so no part of it is silently eaten on the way to your terminal. And nothing
derived may contradict its own record: attendance, degradation, executors, and the rest are
computed from the membership lists rather than stored alongside them.

None of it makes the Committee right. It makes the Committee *checkable*, which is the only
part software can honestly offer.

---

## A note on democracy

> “The trick is not finding the right answers, it's finding the right questions.”

The software does not claim that consensus equals truth. It makes disagreement explicit,
keeps a record of what was argued and what was shown, names what it could not settle, and
prevents deliberation from continuing indefinitely.

If the Committee remains divided, the matter is referred to the Prime Minister.

A victory for democracy.
