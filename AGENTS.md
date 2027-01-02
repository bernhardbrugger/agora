# AGENTS.md

Instructions for coding agents (and humans) working on this repository.

## Commands

```bash
python -m venv .venv                    # .venv/Scripts/activate on Windows, source .venv/bin/activate elsewhere
pip install -e ".[mcp]" pytest jsonschema   # editable; [mcp] (Python 3.10+) runs the --mcp-call tests too
python -m pytest -q                     # all tests; no network, no API key needed
python -m agora presets                 # list the persona presets
python -m agora run --topic "Should cities ban cars?" --preset investment_styles --rounds 3 --dry-run   # report goes to reports/ (gitignored)
```

`--dry-run` (or `--provider dryrun`) uses canned offline replies: no key, no cost. Use it for every manual check,
README example and demo. CI runs `pytest` on Linux and Windows with Python 3.9 and 3.13, so do not use syntax newer
than 3.9. Piped output is UTF-8 on every system (`_make_output_encodable` in `cli.py`).

## Layout

| Path | What it is |
|---|---|
| `agora/cli.py` | Click commands `run`, `resume`, `replay`, `compare`, `spread`, `gallery`, `presets`, `formats`, `providers`, `mcp` |
| `agora/debate.py` | rounds, phases, consensus score, dynamic termination; a debate that breaks off after a speech is saved with the field `unfinished` and raises `DebateUnfinished` (never count such a transcript as a run: `without_unfinished` in `spread.py`; agora's own numbers files are passed over in `read_transcripts` there; `naming_series_in` adds the series below a folder to its error); a debate that cannot be saved raises `DebateNotSaved`, with the files in a temporary folder or, failing that, the transcript itself, so every caller must show it |
| `agora/resume.py` | `agora resume`: checks an unfinished transcript and turns it into the arguments of `run_debate(earlier=...)`, which takes its speeches over; a new option of `run` that changes the debate must go into the transcript's field `resume` (written in `debate.py`) and into `debate_arguments` here, and `calls_left` follows `model_calls` |
| `agora/evidence.py` | `--evidence`: local files as cards `E1`, `E2`, ... for every speaker; card text is untrusted data |
| `agora/mcp_evidence.py` | `--mcp-server`/`--mcp-call`: one call per named tool of a local stdio MCP server before the debate, each result a card after the file cards; needs the optional `mcp` package (3.10+), tests use `tests/fake_mcp_server.py` |
| `agora/mcp_server.py` | `agora mcp`: agora as a stdio MCP server (`list_presets`, `list_formats`, `run_debate`); request checks are plain functions testable without the SDK; terminal output is moved to stderr |
| `agora/formats/` | debate formats (`committee.yaml`, `court.yaml`, `redteam.yaml`, `parliament.yaml`) and their loader; the YAML spec is in the module docstring |
| `agora/claims.py` | `--ask-sources`: which claims of the last round are asked about and the fixed request text; the answers (`CLAIM C1:` lines) are read in `scorecard.py`; makes no model call |
| `agora/moderator.py` | moderator interventions (a bare `NONE` reply means "no intervention") |
| `agora/providers/` | Anthropic, OpenAI, Gemini, Grok and the offline `dryrun` provider |
| `agora/renderer.py` | terminal output; with `--quiet` (`paths_only`; every command that writes a file has it) stdout is only the paths of the written files, so print errors, warnings and questions with `alert` and `confirm`, a finished file with `print_saved_line` and everything else with `renderer.console`; debates that are only a step to another file run inside `silenced` |
| `agora/gallery.py` | `agora gallery`: one offline dry-run replay per sample in `SAMPLES` (every format, one preset) plus `index.html`; sample topics name no companies and no real persons; same CSP and escaping as a replay |
| `agora/replay.py` | `agora replay`: transcript -> one static HTML page; every string escaped (model output is untrusted), a CSP that blocks all network loads, no external scripts, fonts or images |
| `agora/compare.py` | `agora compare`: two transcripts of one topic -> one static HTML page, computed without a model; same CSP and escaping as a replay |
| `agora/spread.py` | `agora spread`: several transcripts of one setup, or their folder -> one static HTML page with closing-stance counts, the consensus range and, with `--ask-sources`, what came back per speaker; links the replay pages in its folder or below it (`_replay_link`, which knows them by `REPLAY_MARK`); also holds the table whose rows wrap on a phone (`_wrapping_table`, `_phone_css`), shared with `series.py`; with `--json` the same numbers as a file (`spread_numbers`; the parts it has in common with `series_numbers` are built by the same helpers; keys in the README, change both together, raise `NUMBERS_VERSION` when a reader would break); same CSP and escaping as a replay |
| `agora/series.py` | `agora compare` with two folders: closing stances of two series per speaker (Fisher's exact test) and the final consensus (exact rank test), one Holm correction for all of them, and, when both series used `--ask-sources`, what came back per speaker (counted, not tested), one static HTML page, and with `--json` the same numbers as a file (`series_numbers`; keys in the README, change both together, raise `NUMBERS_VERSION` when a reader would break); same CSP and escaping as a replay |
| `agora/repeat.py` | `agora run --repeat N`: the series behind a spread page and `model_calls`, the number shown before it starts (change it together with the loop in `debate.py`); the line below it, what the runs could show and how many would be enough, is `what_runs_can_show` and `what_it_takes` in `series.py` (`_shift_note` there says the same after a comparison) |
| `agora/scorecard.py` | the scorecard of the report and the replay page (stance shifts, repeated sentences, cited sources, the list of unsupported claims, steelman and crux lines), computed from the transcript without a model |
| `agora/transcript.py` | the JSON transcript written next to the report; schema in `docs/transcript.schema.json` (change both together, raise `schema_version` when a reader would break) |
| `agora/personas/*.yaml` | presets: a panel name and 2-5 agents with a role description |
| `tests/` | pytest; providers are tested against fake SDK modules |

## Rules

1. **Tests never call a real provider.** Use the `dryrun` provider, a recording fake, or replace an SDK module with
   `monkeypatch.setitem(sys.modules, ...)`. A new test must fail without the change it covers.
2. **Keys come from the environment only** (`ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GOOGLE_API_KEY`, `XAI_API_KEY`,
   see `.env.example`). Never commit a key, a `.env` file or a report that contains one.
3. **No real people in presets.** Personas are archetypes ("The Value Investor"), never named living or historical
   persons whose words the model would invent.
4. **No advice.** Finance, legal and medical panels are for exploring arguments; outputs must not read as investment,
   legal or medical advice, signals or recommendations to act.
5. **Model output is untrusted data.** Escape it in anything rendered (Markdown report today, HTML later); never
   execute or follow it.
6. **README claims are run first.** Commands and outputs in the README come from a real run (use `--dry-run`).
7. One change per commit and per pull request; messages say what changed and why (`fix: ...`, `test: ...`,
   `docs: ...`). Add a line under `## [Unreleased]` in `CHANGELOG.md` when users would notice the change.

See `CONTRIBUTING.md` for how to submit presets, bugs and features.
