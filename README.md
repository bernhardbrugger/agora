<div align="center">

# 🏛️ Agora

### *Structured multi-agent AI debates — with phases, active moderation, and real resolution*

[![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Multi-Provider](https://img.shields.io/badge/providers-Claude%20·%20GPT%20·%20Gemini%20·%20Grok-blueviolet.svg)](#-supported-providers)

**Agora** is a CLI tool that orchestrates high-quality multi-agent AI debates on any topic. Agents don't just take turns talking — they open, rebut, cross-examine, and close. An active moderator intervenes when the debate stalls. A synthesis analyst resolves the outcome with specific recommendations and unresolved cruxes.

📐 **[How it works, as a computational note with live figures](https://bernhardbrugger.github.io/agora/)**

[Features](#features) · [Installation](#installation) · [Quick Start](#-quick-start) · [How It Works](#how-it-works) · [Presets](#-presets) · [Advanced Usage](#advanced-usage) · [Troubleshooting](#-troubleshooting)

</div>

---

## Features

- 🎭 **16 Built-in Presets** — From investment styles to ethics panels to medical boards
- 🔄 **Structured Debate Phases** — Opening → Rebuttal → Cross-Examination → Closing, each with distinct argumentation rules
- 🏛️ **Active Moderation** — The moderator intervenes between rounds with Socratic challenges when the debate stalls or goes in circles
- 📍 **Position Tracking** — Every agent commits to an explicit position each round, making evolution visible
- 🎯 **Dynamic Termination** — Optionally halt early when consensus is reached and jump straight to closing arguments
- 📊 **Consensus Meter** — Visual agreement tracking with round-by-round trend arrows
- 🔍 **Deep Synthesis** — Final analysis covers the real crux, position evolution, common ground, unresolved cruxes, and a concrete recommendation
- 🌊 **Real-time Streaming** — Watch the debate unfold live in your terminal
- 🤖 **Multi-Provider** — Claude, GPT-4o, Gemini, or Grok

---

## 🤖 Supported Providers

| Provider | Flag | Models | API Key |
|----------|------|--------|---------|
| **Anthropic** (default) | `--provider anthropic` | `haiku`, `sonnet`*, `opus` | `ANTHROPIC_API_KEY` |
| **OpenAI** | `--provider openai` | `astra`, `sol`*, `luna`, `gpt4o`, `gpt4o-mini` (until 2027-01-14) | `OPENAI_API_KEY` |
| **Google Gemini** | `--provider gemini` | `flash`*, `pro` (a preview model) | `GOOGLE_API_KEY` |
| **xAI Grok** | `--provider grok` | `grok`* (Grok 4.7), `grok-mini` (the lower-priced Grok 4.3) | `XAI_API_KEY` |

*\* = default model for that provider*

```bash
# Use Claude Sonnet (default)
agora run --topic "Your topic" --preset neutral

# Use GPT-4o
agora run --topic "Your topic" --preset neutral --provider openai

# Use Gemini Flash
agora run --topic "Your topic" --preset neutral --provider gemini --model flash

# Check which providers are configured
agora providers
```

Install optional provider dependencies (from your clone; Agora is not published on PyPI):
```bash
pip install -e ".[openai]"   # For OpenAI / Grok
pip install -e ".[gemini]"   # For Google Gemini
pip install -e ".[all]"      # Everything
```

---

## Installation

### macOS / Linux

```bash
git clone https://github.com/bernhardbrugger/agora.git
cd agora
pip install -e .
agora --help
```

### Windows

```bash
git clone https://github.com/bernhardbrugger/agora.git
cd agora
pip install -e .

# If 'agora' isn't recognised, use:
python -m agora run --topic "Your topic" --preset neutral
```

> **Windows tip:** If `agora` isn't found after install, use `python -m agora` as a reliable alternative.

### Requirements

- Python 3.9+
- An API key for your chosen provider (see table above)

---

## Setup

```bash
# Anthropic (default)
export ANTHROPIC_API_KEY="sk-ant-your-key"

# OpenAI
export OPENAI_API_KEY="sk-your-key"

# Google Gemini
export GOOGLE_API_KEY="your-key"

# xAI Grok
export XAI_API_KEY="your-key"
```

Or create a `.env` file in the project root — Agora will load it automatically.

---

## 🚀 Quick Start

Try the whole flow first without an API key and without cost. `--dry-run` uses canned offline replies: you see the phases, the moderator, the consensus meter and the saved report, but the text is placeholder text, not a debate.

```bash
agora run --dry-run --topic "Should cities ban cars from their centres?" --rounds 3
```

From that run (the speakers alternate between "support" and "oppose", then all close on "support"):

```
  Consensus Meter (Round 1):
  ███████████████████████░░░░░░░░░░░░░░░░░░░░░░░░░░░ 47% — Mixed Positions
  Consensus Meter (Round 2):
  ██████████████████████░░░░░░░░░░░░░░░░░░░░░░░░░░░░ 45% — Mixed Positions
  Consensus Meter (Round 3):
  ███████████████████████████████████████████░░░░░░░ 86% — High Consensus
```

With a key set, a real debate:

```bash
# Classic balanced debate — 5 structured rounds
agora run --topic "Should we colonize Mars?" --preset neutral

# Investment thesis from competing investment styles
agora run --topic "Is NVIDIA overvalued at current prices?" --preset investment_styles

# Ethics panel — 4 competing moral frameworks
agora run --topic "Should AI systems be allowed to make medical decisions?" --preset ethics_panel

# Science panel — empiricist vs. theorist vs. sceptic
agora run --topic "Is consciousness computable?" --preset scientific_panel

# Legal panel — advocate, judge, scholar, policy analyst
agora run --topic "Should social media platforms be liable for user content?" --preset legal_panel

# Medical board — clinician, epidemiologist, bioethicist, economist
agora run --topic "Should organ donation be opt-out by default?" --preset medical_panel

# Startup team — ground-level board meeting
agora run --topic "Should we pivot from B2C to B2B SaaS?" --preset startup_team

# Philosophers at war
agora run --topic "Is it ethical to lie to protect someone's feelings?" --preset philosophy

# Tech builders on product strategy
agora run --topic "Should our startup go open-source?" --preset tech_builders

# Quick pro/con — sharpest 2-agent format
agora run --topic "Should I quit my job to start a company?" --preset devils_advocate
```

---

## How It Works

### Debate Structure

Every debate flows through structured phases — not just open-ended rounds:

```
Round 1 ── Opening Statements
           Each agent stakes their thesis independently.

Round 2-N-2 ── Rebuttals
           Agents quote and counter specific opposing arguments.
           The moderator may inject a Socratic challenge if the
           debate stalls, repeats, or misses a critical dimension.

Round N-1 ── Cross-Examination  (debates with 4+ rounds)
           Agents pose targeted questions directly to named opponents,
           attacking inconsistencies and undefended assumptions.

Round N ── Closing Arguments
           Agents state their final, possibly evolved positions,
           acknowledge the strongest opposing point, and identify
           at least one area of common ground.
```

### Moderator Interventions

Before each round (from Round 2 on), the moderator analyses the transcript and decides whether to inject a challenge. It intervenes when:

- Agents are arguing past each other without genuine engagement
- A critical dimension of the topic has been entirely ignored
- Arguments are being repeated without development
- An unexamined assumption is driving the entire disagreement
- A concrete scenario or edge case would clarify the debate

With `--ask-sources` the moderator also goes after claims without a source. It quotes the figures and studies of the
last round that came without one, up to three per speaker, and asks for a source or a withdrawal:

```text
These claims from the last round came without a source:
- C1, Ana: "Traffic fell 40% after the pilot."
- C2, Ben: "A study found the opposite."
```

The request is fixed text built from the scorecard's claim check, so it costs no extra model call, and it works with
`--no-interventions`, too. The report and the replay page then have a "Source requests" list with what came back
(output of a debate with scripted speakers, not a model):

```text
The moderator asked for a source of 3 claim(s): 1 got one, 1 withdrawn, 1 left open. agora did not open or check the sources; a model can invent one. Claims of the last round are not asked about.

- **C1, Ana** (round 1): Traffic fell 40% after the pilot. **sourced**: [source: City traffic count]
- **C2, Ben** (round 1): A study found the opposite. **withdrawn**: withdrawn
- **C3, Ben** (round 1): Costs rose 3 billion. **open**
```

Together with `--repeat` the spread page counts these outcomes per speaker over all runs, so you see who keeps leaving
claims open and who did so once. The terminal prints the same numbers (again scripted speakers, 4 runs):

```text
Ana: asked about 6 claim(s) in 4 of 4 runs: 2 sourced, 0 withdrawn, 4 left open
Ben: asked about 8 claim(s) in 4 of 4 runs: 2 sourced, 4 withdrawn, 2 left open
```

### Consensus Tracking

After every round, Agora calculates a consensus score combining keyword overlap (Jaccard similarity) and position polarity alignment (from the `POSITION:` sentence each agent must include). The meter shows trends across rounds:

```
Consensus Meter (Round 3):
████████████████████████░░░░░░░░░░ 47% — Mixed Positions
Trend: ▲ +12% (converging)  [24% → 35% → 47%]
```

### Moderator Synthesis

The final synthesis covers eight structured sections:

| Section | What it answers |
|---------|----------------|
| **The Real Crux** | The fundamental disagreement driving everything |
| **Strongest Arguments FOR/AGAINST** | Best-quality arguments, attributed |
| **Position Evolution** | Who shifted, who was rigid, what caused movement |
| **Surprising Insights** | What a casual observer would have missed |
| **Common Ground** | What the agents actually agreed on, even implicitly |
| **Unresolved Cruxes** | Specific empirical/ethical questions that remain open |
| **Final Recommendation** | A concrete, specific answer — not a hedge |
| **Confidence Score** | 0–100 with one-sentence justification |

### Scorecard

The report ends with a scorecard (the replay page shows it too, above the speeches), computed from the transcript with no
model involved, so it costs nothing and is the
same for every provider. It scores the debate, not the truth of the topic. Output of a 3-round `--dry-run` (the
canned speakers repeat their placeholder sentence, which the scorecard counts):

```text
| Agent | Stance by round | Shifts | Moved | Repeats | Sources | Unsupported | Steelman | Crux |
|-------|-----------------|--------|-------|---------|---------|-------------|----------|------|
| The Analyst | for → for → for | 0 | no | 2 | 0 | 0 | 2/2 | 3/3 |
| The Pragmatist | against → against → for | 1 | yes (against → for) | 2 | 0 | 0 | 2/2 | 3/3 |
| The Devil's Advocate | for → for → for | 0 | no | 2 | 0 | 0 | 2/2 | 3/3 |

**Changed position:** The Pragmatist.

**Repeated arguments:** 6 sentence(s) restated a speaker's own earlier sentence (at least 80% the same words).

**Unsupported claims:** 0 sentence(s) gave a figure or leaned on a study, survey or statistic without a `[source: ...]` (a word pattern, not a fact check).

### Evidence

No speaker cited a source.

### Steelman

6 of 6 turn(s) from round 2 on stated the other side's best argument in a `STEELMAN:` line. agora checks that the line is there, not how good it is.

- **The Analyst** (round 2): [dry run] the other side's strongest argument goes here.
- **The Analyst** (round 3): [dry run] the other side's strongest argument goes here.
- **The Pragmatist** (round 2): [dry run] the other side's strongest argument goes here.
- **The Pragmatist** (round 3): [dry run] the other side's strongest argument goes here.
- **The Devil's Advocate** (round 2): [dry run] the other side's strongest argument goes here.
- **The Devil's Advocate** (round 3): [dry run] the other side's strongest argument goes here.

### Cruxes

9 of 9 turn(s) named, in a `CRUX:` line, the question that would change the speaker's position. Each speaker's latest one, what was still open when they last spoke:

- **The Analyst** (round 3): [dry run] the question that would change my mind goes here.
- **The Pragmatist** (round 3): [dry run] the question that would change my mind goes here.
- **The Devil's Advocate** (round 3): [dry run] the question that would change my mind goes here.
```

The stance comes from each turn's `POSITION:` line (`-` when it is missing; that round is not counted as a change of
mind). A repeat is a sentence of 8 or more words that shares at least 80% of its words with one of the same speaker's
earlier sentences.

Every speaker is told to cite figures, studies and statistics inline as `[source: <publication, organisation or URL>]`
and to call a number its own estimate when it has none. **Sources** counts the distinct citations a speaker gave, and
the Evidence list names them. **Unsupported** counts sentences that state a percentage, an amount in millions or
billions or a multiple, or lean on a study, survey, report or statistic, without a citation in the same sentence or
right after it; in a list, every item needs its own. An "Unsupported claims" list quotes them in the order they were
said, so you know what to look up first (output for a short hand-written transcript):

```text
- **Ben** (round 1): Fares rose 50% in two years.
- **Ana** (round 2): A recent study found the opposite.
```

Unsupported does not mean wrong. The list is left out when there is nothing to quote; on the replay page each round
links to the speech.
agora does not open or check a cited source, and a model can invent one: treat the list as "what was claimed", not
"what is true". The replay page shows the same Sources and Unsupported columns and the Evidence list, each cited
source as plain text (a cited URL is never turned into a link).

From round 2 on, every speaker is asked to state, just before its `POSITION:` sentence, the strongest argument of
someone who disagrees with it, in one sentence starting with `STEELMAN:`. **Steelman** shows how many of those turns
had the line (`2/2`; `-` in a one-round debate), and the Steelman list quotes them. agora checks that the line is
there, not whether it is fair or the other side's real best point: read the list to judge that. `STEELMAN:` lines are
left out of Repeats and Unsupported, because they restate the other side. The replay page shows the same Steelman
column and list, each line escaped.

Every turn, from round 1 on, also asks for one sentence starting with `CRUX:` that names the question of fact or value
which, answered the other way, would change the speaker's position. **Crux** shows how many turns had one (`3/3`),
and the Cruxes list quotes each speaker's latest crux: what was still open for them when they last spoke. Like the
steelman, agora checks that the line is there, not whether it is the real crux, and it does not match cruxes across
speakers. `CRUX:` lines are left out of Repeats and Unsupported (a crux is a question, not a claim). The replay page shows the
same Crux column and Cruxes list, each line escaped.

### Evidence cards

Give the speakers material to argue from: every `--evidence` file (UTF-8 text, up to 20 files, each cut at 4,000
characters) becomes a card `E1`, `E2`, ... in the order given. Every speaker sees all cards in every round and is told
to cite one as `[source: E1]`, so a citation points at something you can open instead of a name the model may have
made up.

```bash
agora run --topic "Should cities ban cars?" --agents 2 --rounds 2 --dry-run --evidence pilot-notes.md
```

The report lists the cards under its header, and the scorecard's Evidence list shows who cited which card:

```text
**Evidence cards** (given to every speaker; cite as `[source: E1]`):

- `E1` `pilot-notes.md` (76 characters)
...
- **The Analyst:** E1
- **The Pragmatist:** E1
```

The JSON transcript keeps each card's id, file name and text (field `evidence`), and the replay page shows each card
as a collapsible section (`#card-E1`) before the debate, its text escaped. A card is treated as data, not as
instructions: the prompt fences each one and says so, but a model can still be swayed by what a file says, so only
pass files you trust. When a speaker cites a card id that was never given (`[source: E7]` with only `E1` and `E2`),
the Evidence list ends with a bold `Unknown cards: ...` line in the report and on the replay page. agora checks neither
that a cited card says what the speaker claims nor that the file is true.

#### Evidence from an MCP server

Cards can also come from the tools of a local MCP server (stdio), for example a parliament or market-data server.
agora starts the server, calls each `--mcp-call` tool once with its JSON arguments before round 1, and turns every
result into the next card, numbered after the `--evidence` files. The speakers only see the cards; they cannot call
tools themselves. Needs the optional MCP SDK (Python 3.10+): `pip install "mcp>=1.2"`.

```bash
agora run --topic "Should Austria lower the voting age to 14?" --agents 2 --rounds 2 --dry-run \
  --mcp-server "npx -y parlament-at-mcp" --mcp-call 'parl_suche {"suche": "Wahlalter"}'
```

```text
**Evidence cards** (given to every speaker; cite as `[source: E1]`):

- `E1` `mcp: parl_suche {"suche": "Wahlalter"}` (4000 characters, cut)
```

Name read-only tools only: agora cannot tell a lookup from a tool that changes something and calls exactly what you
list. A tool error, an unknown tool or a server that does not start (60 s limit) stops the run before any report,
with the tool's own message. Tool output is untrusted data like a file card: fenced in the prompt, escaped everywhere.

---

## 🔌 Use it from Claude Desktop (MCP server)

`agora mcp` serves agora over MCP (stdio), so Claude Desktop or any other MCP client can start a debate and read the
report. Needs the optional MCP SDK (Python 3.10+): `pip install -e ".[mcp]"` in your clone. Add it to
`claude_desktop_config.json` (use the full path to `agora`, or to `python` with `"args": ["-m", "agora", "mcp"]`, if
the client does not find it):

```json
{
  "mcpServers": {
    "agora": { "command": "agora", "args": ["mcp", "--output", "/path/to/agora-reports"] }
  }
}
```

Three tools:

| Tool | What it does |
|---|---|
| `list_presets` | the persona presets and their speakers |
| `list_formats` | the formats (committee, court, redteam, parliament) with roles, rounds and disclaimer |
| `run_debate` | `topic` plus `preset`, `format` or `agents`, and optional `rounds`, `provider`, `model`, `dry_run`, `replay`, `evidence`; runs the debate and returns the paths, then the full Markdown report |

`evidence` is a list of up to 20 texts (facts, excerpts, results of other tools the client already has) that become evidence cards `E1`, `E2`, ..., exactly like `agora run --evidence` files: every speaker gets them, each is cut at 4,000 characters, and the report lists them as `` `E1` `from the MCP client, item 1` (45 characters) ``.

A `run_debate` call with `{"topic": "Should cities ban cars?", "format": "redteam", "dry_run": true}` returns (paths
shortened):

```text
Report: ...\agora-reports\debate_should_cities_ban_cars_20261124_125346.md
Transcript: ...\agora-reports\debate_should_cities_ban_cars_20261124_125346.json
Replay: ...\agora-reports\debate_should_cities_ban_cars_20261124_125346.html

# Debate: Should cities ban cars?

**Date:** 2026-11-24 12:53
**Format:** Red Team Review
**Rounds:** 4
**Provider:** dryrun/canned
```

The server reads API keys from its own environment (set them in the client's `env` block for the server, or in a
`.env` file in the directory the client starts it in); without a key only `dry_run` works, and the tool says which
key is missing. Files go to `--output` (default `~/agora-reports`), because desktop clients often start servers in a
directory you never look at. The debate's terminal output goes to stderr, the client's server log. There is no way to
confirm over MCP, so what the CLI asks about is refused: more than 12 rounds or more than 8 speakers. Reading
files (`--evidence`) and calling other MCP servers (`--mcp-call`) are CLI only; over MCP, pass the texts as `evidence`
instead. A real debate makes several model calls per round and can take
minutes, so check your client's tool-call timeout before a long one.

---

## 📋 Presets

| Preset | Agents | Best For |
|--------|--------|----------|
| `neutral` | The Analyst, The Pragmatist, The Devil's Advocate | General-purpose balanced analysis |
| `debate_club` | The Optimist, The Pessimist, The Contrarian, The Pragmatist | Multi-perspective stress testing |
| `devils_advocate` | The Proponent, The Opponent | Quick, sharp pro/con on any topic |
| `investor_panel` | The VC, The Angel, The Sceptic | Startup & investment decisions |
| `investment_styles` | The Value Investor, The Macro Strategist, The Disruption Bull | Investment thesis analysis |
| `startup_team` | CEO, CTO, CFO | Business strategy & technical decisions |
| `tech_builders` | The Product Perfectionist, The Pragmatic Systems Engineer, The Frontier AI Builder | Technology strategy & product decisions |
| `philosophy` | Stoic, Utilitarian, Existentialist, Pragmatist | Ethics, values, life decisions |
| `ethics_panel` | Utilitarian, Kantian, Virtue Ethicist, Care Ethicist | Moral philosophy & applied ethics |
| `scientific_panel` | The Empiricist, The Theorist, The Sceptic, Translational Scientist | Science & research questions |
| `science_archetypes` | The Theorist, The Explainer, The Experimentalist | Scientific intuition & discovery |
| `medical_panel` | Clinician, Epidemiologist, Bioethicist, Health Economist | Healthcare & public health decisions |
| `legal_panel` | The Advocate, The Judge, The Legal Scholar, The Policy Analyst | Legal & regulatory questions |
| `statecraft` | The Crisis Leader, The Reconciler, The Consensus Builder | Geopolitics, policy & leadership |
| `product_design` | The User, The Designer, The Engineer, The PM | Product & UX decisions |
| `crypto_council` | The Maximalist, The DeFi Builder, The Sceptic | Crypto & blockchain evaluation |

```bash
# List all presets with participants
agora presets
```

---

## 🏛️ Formats

A preset only chooses the speakers. A **format** is a whole institution: fixed roles, a fixed sequence of phases,
rules every speaker gets, a disclaimer shown in the terminal and at the top of the report, and the shape of the final
output. It is a YAML file in `agora/formats/` (the spec is at the top of `agora/formats/__init__.py`).

| Format | Roles | Rounds | Final output |
|--------|-------|--------|--------------|
| `committee` | The Bull, The Bear, The Risk Officer, The Quant, The Devil's Advocate | 4 (opening, rebuttal, cross-examination, closing) | The chair's decision memo: thesis, strongest case for and counter, risks, **dissent kept by name**, what would change our minds, unverified claims, an assessment of how the thesis held up |
| `court` | The Prosecution, The Defence, The Expert Witness, The Juror | 4 (same phases) | The judge's judgment: the question and its elements, burden and standard of proof, findings per disputed issue, verdict, **minority opinion**, what would have changed the outcome, assumed facts and unverified law |
| `redteam` | The Plan Owner, The Red Team Lead, The Pre-Mortem Analyst, The Mitigation Engineer | 4 (same phases) | The red-team report: the plan and its assumptions, top risks ranked (stated fact or speculation), assumptions that did not hold, mitigations with cost and remaining risk, **what survived**, tripwires, unverified claims |
| `parliament` | The Sponsor, The Opposition Spokesperson, The Cross-Bench Member, The Committee Rapporteur | 4 (same phases) | The speaker's record of the reading: the bill, the case for and against, every amendment tabled (who moved it, the exact change, accepted or not), the **simulated vote** with each speaker's final position, the **minority report**, committee findings left open, unverified claims |

```bash
agora formats
agora run --format committee --topic "Is a broad index fund overvalued after a strong decade?"
agora run --format court --topic "Did the fictional baker breach the contract by delivering the wedding cake a day late?"
agora run --format redteam --topic "Should we keep all nightly backups in one cloud region?"
agora run --format parliament --topic "A fictional bill: free public transport for students"
```

```text
Available formats:

  committee — Investment Committee (4 rounds)
    Bull, bear, risk officer, quant and devil's advocate test a thesis; the
chair writes a decision memo that keeps the dissent.
    The Bull, The Bear, The Risk Officer, The Quant, The Devil's Advocate

  court — Moot Court (4 rounds)
    Prosecution, defence, a neutral expert and a juror argue a case; the judge
writes a verdict that applies the burden of proof and keeps the minority
opinion.
    The Prosecution, The Defence, The Expert Witness, The Juror

  parliament — Parliamentary Reading (4 rounds)
    A sponsor, the opposition, a cross-bench faction and a committee rapporteur
read a bill; the speaker writes the record of amendments, the simulated vote 
and the minority report.
    The Sponsor, The Opposition Spokesperson, The Cross-Bench Member, The 
Committee Rapporteur

  redteam — Red Team Review (4 rounds)
    A plan's owner defends it while a red team, a pre-mortem analyst and a
mitigation engineer try to break it; the report ranks the risks and says what
survived.
    The Plan Owner, The Red Team Lead, The Pre-Mortem Analyst, The Mitigation
Engineer
```

The committee is an educational exercise: every speaker is told never to recommend buying, selling, holding or
sizing a position, and the memo assesses the argument, not a trade. It is not investment advice. The court is a moot court
for learning how arguments meet a burden of proof: use fictional or historic public cases, never real ongoing cases or
private persons; agents are told to mark assumed facts and not to present laws they are unsure of as real. It is not
legal advice. The red-team review attacks a plan, product or decision before reality does: it critiques ideas, not
people, and stays at design level (agents are told never to write exploit code or attack instructions, or to aim at a
real system or person). The parliamentary reading is a civics exercise: the factions are fictional, speakers are told never to name or impersonate a real party or politician and to mark each proposed change as `AMENDMENT:`, and the vote is a simulation inside the debate, not a forecast of any real vote. `--format` cannot be combined with `--preset`, and the format fixes the number of rounds.

---

## Custom Personas

Create your own panel with a YAML file:

```yaml
# my_panel.yaml
name: "My Custom Panel"
agents:
  - name: "The Optimist"
    role: "You always see the bright side and focus on opportunities. You are rigorous about it — you back optimism with historical evidence of progress and specific mechanisms, not just positive thinking."
  - name: "The Realist"
    role: "You ground every discussion in data, constraints, and precedent. You challenge optimism when it outpaces evidence, and pessimism when it ignores real solutions."
  - name: "The Contrarian"
    role: "You challenge whatever position is emerging as consensus. You are not negative — you stress-test ideas by arguing the minority position to ensure no angle goes unexplored."
```

Then run it with `--agents` by name, or drop it in the `agora/personas/` directory of your checkout (editable install) and use `--preset my_panel`.

---

## Advanced Usage

```bash
# More rounds for deeper analysis (5 is the default)
agora run --topic "Topic" --preset ethics_panel --rounds 7

# Dynamic termination: stop when consensus is reached, jump to closing
agora run --topic "Topic" --preset neutral --dynamic

# Adjust the convergence threshold (default: 0.75)
agora run --topic "Topic" --preset neutral --dynamic --convergence 0.65

# Disable moderator interventions between rounds
agora run --topic "Topic" --preset debate_club --no-interventions

# Ask for a source of every figure or study that came without one (no extra model calls)
agora run --topic "Topic" --preset neutral --ask-sources

# Disable streaming (show full responses after completion)
agora run --topic "Topic" --preset neutral --no-stream

# For scripts: print only the paths of the written files, one per line (report, transcript, then what --replay, --repeat
# and --json add). Errors, warnings and the question about the cost go to stderr; a paid series still asks without --yes.
agora run --topic "Topic" --preset neutral --quiet

# replay, compare, spread and gallery take --quiet too, so one command can feed the next: hold two debates that differ in
# one setting and compare them; the only output is the path of the page (bash; add --dry-run to try it for free)
a=$(agora run --topic "Topic" --preset neutral --rounds 3 --quiet | grep '\.json')
b=$(agora run --topic "Topic" --preset neutral --rounds 4 --quiet | grep '\.json')
agora compare "$a" "$b" --quiet

# Use a specific model
agora run --topic "Topic" --preset startup_team --model opus
agora run --topic "Topic" --preset neutral --provider openai --model luna

# Save reports to a custom directory. Each run writes debate_<topic>_<time>.md and, with the same name,
# a .json transcript (rounds, phases, scores, moderator, synthesis; schema: docs/transcript.schema.json)

# Turn a transcript into one self-contained HTML page (positions per round, consensus, the scorecard,
# every speech, the synthesis; loads nothing from the network, so it can be shared as a file)
agora replay ./my_reports/debate_topic_20261119_155605.json            # writes the .html next to it
agora run --topic "Topic" --preset neutral --replay                    # or write it right after the debate
agora run --topic "Topic" --preset neutral --output ./my_reports
# If the folder cannot be written when the debate is over (disk full, network drive gone), both files go to a temporary
# folder that the error names; if that fails too, the transcript is printed to stderr. The exit code is 1.

# If a debate breaks off (provider error, used-up quota, Ctrl+C), the speeches finished so far are saved as
# debate_<topic>_<time>_unfinished.md and .json, without a synthesis; the exit code is 1. agora replay shows them, agora
# spread and the comparison of two folders pass over them by name.
# agora resume goes on from there with the same provider, model and settings. It takes the finished speeches over and calls
# the model only for the missing ones and the synthesis; a speech that was cut off half-way is asked for again. The result
# is a new debate next to the unfinished file (or in --output), which stays as it is.
agora resume ./my_reports/debate_topic_20270102_120000_unfinished.json

# Compare two debates on the same topic (another model, format or number of rounds) on one HTML page: what was
# different in the setup, each speaker's stance per round, consensus, open questions (CRUX: lines), both syntheses.
# No model is called. Different topics are refused unless you add --any-topic.
agora compare ./run_a/debate_topic_20261223_120000.json ./run_b/debate_topic_20261223_121500.json

# How much of the result is chance? Hold the same debate 5 times: how often each speaker ends for or against, and the
# range of the consensus score. The number of model calls is shown and confirmed first (--yes skips the question),
# next to what a comparison with a second series of that length could find at all: 5 runs a side miss most shifts.
# It also names the runs, and their model calls, that would find a medium shift in at least 80% of cases.
# All reports, transcripts and spread.html go to their own folder. If a run fails, the finished ones are kept.
# With --replay each run gets its replay page, too, and the table of all runs on spread.html links to it.
agora run --topic "Topic" --preset neutral --repeat 5
agora run --topic "Topic" --preset neutral --repeat 5 --replay
agora run --topic "Topic" --preset neutral --repeat 5 --ask-sources    # also counts who sourced, withdrew or left claims open
agora run --topic "Topic" --preset neutral --repeat 5 --dry-run        # free; shows the layout, canned runs never differ
agora spread ./my_reports/repeat_topic_20261228_120000                 # the same page again, from the folder of a series
agora spread ./runs/one.json ./runs/two.json ./runs/three.json         # or from single transcripts you already have
agora spread ./my_reports                                              # no series itself: an error that names the series in it
# The numbers of the page as a JSON file, for a table or chart of your own (keys: see below); works with spread and --repeat
agora spread ./my_reports/repeat_topic_20261228_120000 --json numbers.json
agora run --topic "Topic" --preset neutral --repeat 5 --json numbers.json

# Does another model, format or panel really change where the speakers end up? Repeat both setups, then give the two
# folders: each speaker's closing stances and the final consensus of both series, with exact tests that tell a
# difference from chance. When a speaker shows no difference, the page says how often runs like these would find a medium
# shift, and how many it takes. If both series ran with --ask-sources, it also counts per speaker what was sourced,
# withdrawn or left open in each.
agora compare ./runs_a/repeat_topic_20261228_120000 ./runs_b/repeat_topic_20261228_123000
# The same numbers as a JSON file, for a table or chart of your own over several comparisons (keys: see below)
agora compare ./runs_a/repeat_topic_20261228_120000 ./runs_b/repeat_topic_20261228_123000 --json numbers.json

# Sample gallery: one offline --dry-run replay per format (committee, court, redteam, parliament) and one preset, plus an
# index.html linking them; static files that can be served as they are. The speeches are canned placeholder
# text, so the pages show the layout, not real arguments (the index page says so).
agora gallery --output ./gallery

# Use custom agent names (each gets a generic analytical persona)
agora run --topic "Should we raise prices?" --agents "CFO,Head of Sales,Customer Success Lead"

# Generate a 4-agent neutral panel
agora run --topic "Topic" --agents 4
```

What `agora compare FOLDER FOLDER --json FILE` writes. `a` is the first folder, `b` the second; `null` means the page has nothing to say there either:

| Key | Meaning |
|---|---|
| `schema`, `schema_version` | `agora.series_comparison`, `1` |
| `series.a`, `series.b` | folder `name`, `topic`, `runs`, `model`, `format`, `planned_rounds`, `asked_for_sources`; `canned` (`--dry-run` replies), `differs_inside` (what is not equal between the runs of this series), `consensus_percent` (`low`, `median`, `high`) and `consensus_percent_each_run` |
| `setup_differs` | what differs between the two series, for example `["model"]` |
| `level`, `tests` | the 5% level and the number of tests corrected together |
| `speakers` | per speaker `result` (`different`, `could be chance`, `too few runs`, `not in both series`), `p`, and in `a` and `b` the `runs` with the closing stances `for`, `against`, `neutral`, `no_position` |
| `consensus` | `result`, `p`, and `higher` (`a` or `b`, only when the result is `different`) |
| `source_requests` | `null` when neither series used `--ask-sources`; otherwise `runs` and `claims` per series and, when both asked about a claim, per speaker `sourced`, `withdrawn`, `open` |
| `headline`, `notes`, `disclaimers` | the sentences on the page; keep them with the numbers |

`p` is unrounded and already corrected (Holm) for the tests of this one comparison. Putting several comparisons into one table adds tests that this correction does not know about. The command refuses a FILE that is a transcript or a `.json` inside one of the two folders or any other series; those folders are for runs. A numbers file that is already there (agora allowed it before 2026-12-31) is passed over and named, by `agora spread` too; any other `.json` that is no transcript ends the command with an error.

What `agora spread ... --json FILE` and `agora run --repeat N --json FILE` write about one series. Keys that the table above has too mean the same here:

| Key | Meaning |
|---|---|
| `schema`, `schema_version` | `agora.spread`, `1` |
| `series` | the same keys as `series.a` above; `name` is the folder of the transcripts, `null` when they come from several |
| `speakers` | per speaker `runs` with the closing stances `for`, `against`, `neutral`, `no_position`; `runs_with_a_changed_position`; `same_in_all_runs` (the stance, or `null`) |
| `rounds` | per round the number of `runs` that held it and `consensus_percent` (`low`, `median`, `high`) |
| `source_requests` | `null` when no run used `--ask-sources`; otherwise `runs` that did, `claims`, and per speaker `runs`, `runs_with_a_request`, `claims`, `sourced`, `withdrawn`, `open`, `open_per_run` (`low`, `high`). `runs` is 0 for a speaker who was in none of those runs; the zeros next to it mean "not asked" |
| `each_run` | per run the `transcript` file name, `rounds`, `consensus_percent` and the `closing` stance of each speaker (`null`: not in that run) |
| `could_still_differ` | the share of further runs in which a result that was the same every time could still come out differently (upper 95% limit) |
| `headline`, `notes`, `disclaimers` | the sentences on the page; keep them with the numbers |

The command refuses a FILE that is a transcript or a `.json` in the folder of the transcripts or of any other series (two or more debates on one topic and no foreign `.json`). `agora run` checks this before the first model call. When a series stops early, the file covers the finished runs (at least two) and the command still ends with an error.

---

## Limitations

Agora is a small hobby project. Know what you are getting:

- **Tests cover the logic, not the models.** CI runs `pytest` on Linux and Windows (Python 3.9 and 3.13): phases, consensus scoring, presets, reports and the `run` command end to end through `--dry-run`. No test calls a real provider, so the provider code (API calls, retries, model IDs) is only checked by running debates by hand.
- **Not on PyPI yet.** Install from the repository: `pip install git+https://github.com/bernhardbrugger/agora` or the clone shown above. The presets ship inside the package (`agora/personas/`); to add your own, use an editable install (`pip install -e .`) and drop the YAML there.
- **Model aliases are pinned model IDs** (for example `sonnet` → `claude-sonnet-5-5`, `flash` → `gemini-3.8-flash`, `sol` → `gpt-6.2-sol`; the Anthropic and Gemini ones were last checked on 2026-11-26, the OpenAI ones on 2026-11-28). Providers retire models; if an alias fails, pass a current full model ID with `--model`. Gemini runs on the Google Gen AI SDK (`google-genai`); the Gemini path is tested against a fake SDK only, not against the live API.
- **The scorecard reads words, not meaning.** A stance comes from simple word matching on the `POSITION:` line, and a repeat is word overlap, so a paraphrased argument is not caught. "Unsupported" is a word pattern too: it misses claims phrased without a figure or a study word, and cited sources are listed, never checked. The steelman and crux checks only see whether a `STEELMAN:` or `CRUX:` line is there, not whether it is fair or the real crux.
- **`--ask-sources` can invite made-up sources.** "Sourced" means the speaker named something in a `CLAIM C1:` line, not that it exists or says what is claimed. The request tells speakers to withdraw rather than invent; whether real models do has not been measured, it was checked with scripted replies only. The counts on the spread page and in the comparison of two series add up the same lines over the runs; claims of one run depend on each other, so read them as a description, not as a test.
- **A comparison shows differences, not causes.** `agora compare` matches speakers by exact name and puts two transcripts side by side. Two runs of the same model on the same topic already differ by chance, so one pair does not show that the model, format or evidence made the difference. Use `--repeat` on each side and compare the two folders.
- **Comparing two series finds large shifts, not small ones.** Closing stances get Fisher's exact test per speaker, the final consensus an exact rank test (Mann-Whitney), all corrected together with Holm's method at the 5% level; the arguments are not compared. With 3 speakers that makes 4 tests, and a complete swing needs at least 5 runs on each side. A speaker who goes from 90% "for" to 10% is found in 87% of cases with 10 runs each, one who goes from 90% to 50% in only 15% (50% with 20 runs, 97% with 50); at least 80% takes 31 runs each. In a simulation with bell-shaped scores, a consensus shift as large as the usual run-to-run spread (one standard deviation) was found in 28% of cases with 10 runs each and 66% with 20. "Could be chance" is therefore not "the same". `agora run --repeat` prints these stance figures for your number of runs and speakers, and the runs and model calls that 80% would take, before the first paid call; `agora compare` repeats them next to a result that shows no difference, for series of equal length up to 50 runs. They count one speaker as the only difference and leave out the consensus. The consensus score counts stances too, so the two results are not independent. Checked with scripted replies only; no paid series has been compared.
- **The spread needs many runs to say much.** `agora run --repeat` counts closing stances and the consensus range over repeats of one setup. After 5 identical results another one could still come up in as many as 45% of further runs (95% confidence limit; 26% after 10), and the page says so. It inherits the word matching of the scorecard, and a stable answer is a habit of the model, not a proof. Tested with scripted replies only; no paid series has been run.
- **The consensus meter is a rough heuristic.** It combines keyword overlap with simple word matching on each agent's `POSITION:` line. It does not understand meaning and can misread negations.
- **Every agent is the same underlying model** playing a role. Debates can converge because of that, not because an argument won.
- **Personas are archetypes, not real people.** The presets describe styles of thinking (for example the value investor or the crisis leader). They deliberately do not name or imitate real people, living or dead; before 2026-11-16 four presets did, and they were replaced for that reason. Your own presets should follow the same rule.
- **Not advice.** Output is generated text for thinking things through. It is not investment, financial, legal or medical advice. Check facts before acting on anything.
- **Cost.** A default 5-round debate with 3 agents makes roughly 20 model calls (turns, moderator checks, synthesis) and you pay for them on your own API key. `--repeat N` costs N times that.

---

## 🔧 Troubleshooting

### `agora` command not found (Windows)

```bash
python -m agora run --topic "Your topic" --preset neutral
```

Or add Python's Scripts directory to your PATH:
```bash
python -c "import site; print(site.getusersitepackages().replace('site-packages','Scripts'))"
```

### Garbled characters in redirected output (Windows)

`agora run ... > debate.txt` writes UTF-8, also on Windows, so open the file as UTF-8. Windows PowerShell 5.1 decodes the
output of a program itself before it writes the file; tell it to expect UTF-8 first:

```powershell
[Console]::OutputEncoding = [Text.Encoding]::UTF8
```

If you set `PYTHONIOENCODING`, agora keeps that encoding and prints `?` for characters it lacks.

### API key not found

Agora checks for the key matching your provider. Make sure the right variable is set:

```bash
# Anthropic (default)
export ANTHROPIC_API_KEY="sk-ant-..."

# Check which providers are ready
agora providers
```

### Python version errors

Agora requires Python 3.9+:
```bash
python --version
```

---

## Contributing

Contributions are welcome:

- 🐛 Report bugs via [GitHub Issues](https://github.com/bernhardbrugger/agora/issues)
- 💡 Suggest or submit new presets (drop a YAML in `agora/personas/` and open a PR)
- 🔧 Submit pull requests — see [CONTRIBUTING.md](CONTRIBUTING.md)
- ⭐ Star the repo if it helped you think through a tough decision

---

## License

MIT — see [LICENSE](LICENSE) for details.

---

<div align="center">

*If this tool helped you think through a tough decision, consider starring the repo.*

</div>
