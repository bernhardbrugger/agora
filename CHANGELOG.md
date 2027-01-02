# Changelog

All notable changes to agora. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).
No version has been tagged or published to PyPI yet; the versions below are the ones set in `setup.py` (now `pyproject.toml`),
reconstructed from the git history.

## [Unreleased]

### Fixed
- `agora spread FOLDER` and `agora compare FOLDER FOLDER` name the series in a folder that is none itself, for example the
  one given to `agora run --repeat` as `--output`: the newest first, each path on a line of its own to copy, ten at most.
  Until now the error only said that the folder has too few transcripts or mixes topics. Folders inside those are not read.
- `agora compare FOLDER FOLDER` and `agora spread` pass over the numbers files that agora itself wrote with `--json` and
  name them. Until now one such file among the runs, where agora let you put it at first, ended the command with "is not
  an agora transcript". Any other foreign `.json` is still an error, and `agora spread` now names a file that is not JSON.
- A debate that breaks off (provider error, used-up quota, Ctrl+C) keeps its finished speeches. Until now everything was
  lost, because files were only written after the synthesis. Report and transcript are saved as `..._unfinished.md` and
  `.json` and say that and why the debate broke off; `agora replay` shows them. `agora spread` and the comparison of two
  folders pass over such a debate and name it, the comparison of two debates refuses it. The exit code is 1, also after
  Ctrl+C (0 until now while streaming), and `agora mcp` answers with a warning and the report. Transcripts have a new
  optional field, `unfinished`; the speech that was being written is not kept.
- A debate that is finished but cannot be saved (disk full, network drive gone) is no longer lost: report and transcript go
  to a temporary folder that is named with the error, exit code 1. If that fails too, the transcript is printed to stderr.
  A series stops there instead of paying for more runs, and `agora mcp` answers with a warning and the report. No cut-off
  file stays behind. A replay page that cannot be written is a message now, not a traceback.
- `agora run` and `agora mcp` check that the report folder can be written before the first model call. Until now a debate
  ran to its end, was paid for and then lost with a traceback when `--output` was a file or not writable, and
  `agora run --repeat` with a file as `--output` never ended on Windows.
- When the page is written but the `--json` file cannot be, `agora spread`, `compare` and `run --repeat` show the results
  and the path of the page before the error; the exit code stays 1. Until now only the error appeared, also after a paid
  series, and nothing said that the page was there.
- `--json FILE` of `agora run --repeat`, `spread` and `compare` refuses a `.json` file inside the folder of any finished
  series, `agora run` before the first model call. Until now only the folders just being read were protected, and a
  numbers file among the runs of another series ended the next comparison of that series with an error.
- A topic, a speaker's name or a folder with square brackets is shown as typed in the terminal. Until now `[red]` was
  left out, and `[/b]` in a topic or a name ended `agora run` with a `MarkupError` before the first round.
- `agora replay`, `compare` and `gallery` say which file or folder they cannot write and end with exit code 1. Until now
  they ended with a Python traceback; `agora spread` already did it right.
- An API error or a wrong option value with square brackets is shown as it is. Until now `limit [requests] hit` lost the
  word in brackets, and `[/b]` ended the command with a `MarkupError` instead of the message.
- `agora run --repeat N` writes the spread page of the finished runs also when a run fails or is stopped with Ctrl+C while
  streaming, which is the default. Until now only `--no-stream` did, and Ctrl+C ended with exit code 0.
- On Windows, `agora run ... > file` and other redirected or piped output no longer ends with a `UnicodeEncodeError` on the
  first emoji: such output is UTF-8 now, without setting `PYTHONIOENCODING`. An encoding set there is kept, and
  characters it lacks are printed as `?`.

### Changed
- The page of `agora compare FOLDER FOLDER` fits a phone: below 640 px each row wraps, with series A and B side by side
  under the speaker, instead of a table that hides B until it is scrolled sideways. Wider screens look as before.
- The page of `agora spread` and `agora run --repeat` fits a phone in the same way: every run is a block with the stance
  of each speaker, the final consensus and the file name, instead of a table up to four times as wide as the screen.
- On wider screens the table "Every run" of that page puts the file name below its run instead of in a column of its own.
  With up to five speakers it no longer has to be scrolled sideways to reach the final consensus.

### Added
- `agora resume FILE` goes on with a debate that broke off, from its `..._unfinished.json`: the finished speeches are taken
  over, and the model is called only for the missing ones and the synthesis. Provider, model and settings are those of the
  debate; the result is saved as a new debate and counts in its series. The error of a debate that breaks off names the
  command. Unfinished transcripts have a new optional field for it, `resume`; those saved without it cannot be resumed.
- The table "Every run" of the spread page links each run to its replay page when one lies next to the transcript, as after
  `agora run --repeat N --replay`. The links are relative, so the folder can be moved or shared; a replay that is not in
  the folder of the spread page or below it gets no link.
- `agora spread FOLDER` takes the folder of a series, as `agora compare` does, instead of every transcript by name.
- `agora replay`, `compare`, `spread` and `gallery` take `--quiet` (`-q`) as well: only the paths of the written files on
  stdout, errors on stderr, so the output of one command can be the input of the next.
- `agora run --quiet` (`-q`) prints only the paths of the files it wrote, one per line, so a script can pick them up.
  Warnings, errors and the question about the cost of a paid series go to stderr; exit codes are the same as without it.
- `agora spread ... --json FILE` and `agora run --repeat N --json FILE` also write the numbers of one series (stances per
  speaker, consensus per round, source requests, every run) to a JSON file. Keys shared with `agora compare --json` have
  the same name and meaning. A FILE that is a transcript is refused before the first model call.
- `agora compare FOLDER FOLDER --json FILE` also writes the numbers behind the page (counts, corrected p-values, consensus
  scores, source requests, setup) to a JSON file, for a table or chart over several comparisons. The keys are in the
  README. It refuses to overwrite a transcript or to put the file among the runs of a series.
- `agora compare FOLDER FOLDER` shows per speaker what came back in both series when the moderator asked for sources
  (`--ask-sources`): sourced, withdrawn or left open, on the page and in the terminal. The counts are not tested. When
  only one series asked, the page says so instead of showing the other as clean.
- `agora compare FOLDER FOLDER` says what an unclear result is worth: how often series of this length find a medium shift
  of one speaker (90% "for" to 50%), and how many runs in each series would find it in at least 80% of cases. The figures
  are the ones `agora run --repeat` shows beforehand. For series of unequal length it only names the runs needed.
- The spread page (`agora spread`, `agora run --repeat N`) counts per speaker what came back when the moderator asked for
  sources (`--ask-sources`): sourced, withdrawn or left open, and in how many runs. The terminal prints the same. Runs
  without the switch are left out and named.
- `agora run --repeat N` also names how many runs per series would find a medium shift of one speaker (90% "for" to 50%)
  in at least 80% of cases, and the model calls that takes, or says that 50 runs are not enough for the panel.
- `agora run --repeat N` says before the first call what a comparison with a second series of N runs could find at all:
  how often it would notice a large and a medium shift of one speaker, or that N is too few for any. The numbers come
  from the exact test `agora compare` uses.
- `agora compare FOLDER FOLDER` also tests the final consensus score of the two series (exact Mann-Whitney rank test,
  equal scores allowed) and says in which series it is higher. It shares one correction with the stance tests, so a
  speaker's result now needs slightly stronger evidence than before. Runs without a score are left out and named.
- `agora run --ask-sources` (off by default): from round 2 on, the moderator quotes the unsupported claims of the last
  round, up to three per speaker, and asks for a source or a withdrawal. The scorecard lists every request with what
  came back: sourced, withdrawn or left open. It costs no extra model call. The transcript records the switch and the
  requests in two optional fields, and the compare and spread pages name the switch as a difference in the setup.
- `agora compare FOLDER FOLDER`: two series of repeated debates (each from `agora run --repeat`) on one HTML page. Per
  speaker it shows the closing stances of both series and an exact test, corrected for the number of speakers, that
  tells a difference from chance. It says when there are too few runs, when a series is not made of pure repeats and
  when the setups differ in more than one thing. No model involved. Two single transcripts work as before.
- The scorecard quotes every unsupported claim with its speaker and round, in the report and on the replay page, where
  the round links to the speech. Before, it only said how many there were. For an older transcript, run
  `agora replay` again.
- `agora run --repeat N`: the same debate N times (2 to 50), to see how much of the result is chance. It prints the
  number of model calls and asks before the first paid one (`--yes` skips every such question). Reports and transcripts
  go to their own folder; when a run fails or is stopped, the finished ones are kept and no further call is made.
- `agora spread RUN.json RUN.json ... [-o PAGE]`: one self-contained HTML page over several transcripts of the same
  debate: closing stances per speaker, lowest, median and highest consensus per round, every run, open questions and
  syntheses. It says when the setups differ and how little a few identical runs prove. No model involved.
- `agora compare FIRST.json SECOND.json [-o PAGE]`: two debates on the same topic side by side on one self-contained
  HTML page: differences in the setup, each speaker's stance per round and closing stance, consensus per round, the
  latest crux of each speaker, scorecard totals and both syntheses. Computed from the transcripts, no model involved.
  Two different topics are refused unless `--any-topic` is given.
- Project page in `docs/` (served by GitHub Pages): a computational note that states the phase map, the polarity
  of a `POSITION:` line, the consensus score, the `--dynamic` stop rule and the scorecard's repeat test as
  equations, with three interactive figures that run JavaScript ports of these functions on a short fictional
  debate. The ports give the same values as `agora/debate.py` (checked on the demo text and 400 random inputs).
  Latin Modern (GUST Font License) and KaTeX (MIT) are vendored, so the page loads nothing from other hosts.
- `agora run --format parliament`: an educational parliamentary reading (sponsor, opposition spokesperson,
  cross-bench member, committee rapporteur) of a bill. Speakers mark proposed changes as `AMENDMENT:`; the
  speaker's record lists every amendment, a simulated vote with each speaker's final position and a minority
  report. The factions are fictional: speakers are told never to name or impersonate a real party or politician,
  and the disclaimer says the vote is not a forecast of any real vote. The sample gallery gets a page for it.
- Sample gallery: `agora gallery [--output DIR]` (default `gallery/`) runs one offline `--dry-run` debate per format
  (committee, court, redteam with two evidence cards) and one preset, writes each replay page and an `index.html`
  that links them. All static, same Content-Security-Policy and escaping as a replay page, terminal kept quiet while
  the four debates run. The speeches are canned placeholder text; the index page says the pages show the layout,
  not real arguments.
- MCP server: `agora mcp [--output DIR]` serves agora over stdio with the tools `list_presets`, `list_formats` and
  `run_debate`, so Claude Desktop or another MCP client can start a debate (preset, format or agents; any provider or
  `dry_run`) and gets the report with the paths of report, transcript and replay page. Files go to `~/agora-reports`
  by default; the debate's terminal output goes to stderr so stdout stays the protocol channel. What the CLI asks to
  confirm (more than 12 rounds, more than 8 speakers) is refused over MCP. Optional extra `agora-debate[mcp]`
  (Python 3.10+); a test runs a debate through a real stdio connection.
- Evidence from an MCP server: `agora run --mcp-server "CMD" --mcp-call 'TOOL {JSON}'` (repeatable) starts a local
  stdio MCP server, calls each named tool once before round 1 and turns every result into the next evidence card
  (`mcp: TOOL {args}`), numbered after the `--evidence` files and limited by the same 20 cards and 4,000 characters.
  Speakers see only the cards and cannot call tools. A tool error, an unknown tool or a server that does not start
  (60 s) stops the run with the tool's message. Optional extra `agora-debate[mcp]` (Python 3.10+); CI runs the tests
  against a fake stdio server in `tests/fake_mcp_server.py`.
- Evidence cards: `agora run --evidence FILE` (repeatable, up to 20 UTF-8 files, each cut at 4,000 characters) gives
  every speaker the files as cards `E1`, `E2`, ... with a rule to cite them as `[source: E1]`; the cards are fenced in
  the prompt and marked as data, not instructions. The report lists the cards, the transcript records them in an
  optional `evidence` field (schema updated, version unchanged), and the dry-run provider cites the first card.
  agora does not check that a citation matches the card. The replay page shows the cards as collapsible sections
  before the debate (anchor `#card-E1`), title and text escaped. A citation of a card id that was never given
  (`[source: E7]` with only `E1`-`E2`) is named in an `Unknown cards` line under the Evidence list, in the report and
  on the replay page.
- Crux check: every turn asks for one `CRUX:` sentence, the question of fact or value that would change the
  speaker's position; the report's scorecard shows per speaker how many turns had one (`given/asked`) and lists each
  speaker's latest crux. It checks presence, not quality, and does not match cruxes across speakers. `CRUX:` lines do
  not count as repeats or unsupported claims. The dry-run provider emits a placeholder crux line. The replay page shows
  the Crux column and Cruxes list too, each line escaped.
- Steelman check: from round 2 on, speakers are asked for one `STEELMAN:` sentence that states the other side's
  strongest argument; the report's scorecard shows per speaker how many of those turns had one (`given/asked`) and
  quotes them in a Steelman list. It checks presence, not quality. `STEELMAN:` lines do not count as repeats or
  unsupported claims. The dry-run provider emits a placeholder steelman line. The replay page shows the Steelman
  column and list too, each line escaped.
- Evidence in the report: speakers are told to cite figures, studies and statistics inline as `[source: ...]`; the
  scorecard counts each speaker's distinct sources and "unsupported" sentences (a figure or a study/statistic cue
  without a citation), and an Evidence list names what was cited. Sources are listed as claimed, never checked.
  The replay page shows the Sources and Unsupported columns and the Evidence list too, each source escaped and
  shown as text, never as a link.
- A scorecard at the end of every report, computed from the transcript without a model: each speaker's stance by
  round, how often it shifted, who changed position from opening to closing, and how many sentences restated the
  speaker's own earlier sentence. It scores the debate, not the truth of the topic. The replay page shows the
  same scorecard, derived from the transcript (so older transcripts get it too).
- Debate formats: `agora run --format committee` runs an investment committee (bull, bear, risk officer, quant,
  devil's advocate; 4 fixed phases) whose moderator writes a decision memo that keeps the dissent, with a
  "not investment advice" disclaimer in the terminal and the report. `agora formats` lists them; the YAML spec is
  in `agora/formats/__init__.py`, and formats ship inside the package. The transcript records the format
  (optional `format` field) and the replay page shows its name and disclaimer.
- `agora run --format court`: an educational moot court (prosecution, defence, neutral expert, juror) whose
  judge writes a judgment with the burden of proof applied, a verdict and the minority opinion; "not legal
  advice", fictional or historic public cases only.
- `agora run --format redteam`: a red-team review (plan owner, red team lead, pre-mortem analyst, mitigation
  engineer) whose report ranks the risks, lists mitigations with their remaining risk, keeps what survived and
  names tripwires; it critiques ideas, not people, and stays at design level (no exploit code or attack steps).
- `agora run --replay` writes the HTML replay page right after the debate, next to the report.
- `agora replay TRANSCRIPT.json [-o page.html]`: one self-contained HTML page with a position grid
  (for/against per agent and round, linked to the speech), the consensus per round, every speech, the
  moderator's interventions and the synthesis. It loads nothing from the network and escapes all model text.
- Every run also writes a JSON transcript next to the Markdown report (same name, `.json`): agents,
  rounds with phase, consensus score, moderator intervention and each turn's `POSITION:` and polarity, plus
  the synthesis. Documented as a JSON Schema in `docs/transcript.schema.json` (version 1).
- `agora run --dry-run` (same as `--provider dryrun`): a full debate offline with canned, deterministic
  answers, no API key and no cost.
- Tests (64) for debate phases, the consensus score, presets, agent specs, reports, the dry run, the
  moderator and the OpenAI/Gemini providers (against fake SDKs, no network); CI on Linux and Windows,
  Python 3.9 and 3.13.
- MIT `LICENSE` file (the README and `setup.py` already declared MIT).

### Changed
- The Gemini provider runs on the Google Gen AI SDK (`google-genai`, extra `.[gemini]`) instead of
  `google-generativeai`, which Google marks as deprecated. Rate-limit retries also recognise an HTTP 429 code,
  and an answer without text (for example a blocked one) raises a clear error instead of returning nothing.
- Package metadata moved from `setup.py` to `pyproject.toml` (PEP 621): Python 3.13 classifier, SPDX licence,
  project links for issues and the changelog. `setup.py` stays as a one-line shim. The built wheel and sdist pass
  `twine check`.
- The presets that put words in the mouths of real people were replaced by archetypes:
  `investment_styles`, `tech_builders`, `statecraft`, `science_archetypes`.
- README: a Limitations section, install instructions for the optional providers, and an honest
  account of what is tested.

### Fixed
- `replay`, `compare` and `spread` refuse to write HTML over any of their input transcripts, even through a file link.
- Two debates on the same topic that ended in the same second wrote to the same file, so the first report and its
  transcript were lost (five quick `--dry-run` debates left one report). The later one now gets `_2`, `_3`, ...
- The Grok aliases `grok` (default) and `grok-mini` pointed to `grok-3` and `grok-3-mini`, which no longer appear
  in xAI's model list. They now mean `grok-4.7`, the flagship on that list, and `grok-4.3`, its lower-priced text
  model (xAI names no small model). Read from docs.x.ai/docs/models on 2026-11-28; xAI's deprecation page answered
  404, so a shutdown date for `grok-3` is not known. Not called live.
- The default OpenAI alias `gpt4o` points to GPT-4o, which OpenAI shuts down on 2027-01-14, and `o1` and `o3-mini`
  were shut down on 2026-10-23. New aliases `astra`, `sol` (now the default) and `luna` mean `gpt-6.2-astra`,
  `gpt-6.2-sol` and `gpt-6-luna`; `o1` and `o3-mini` are gone, `gpt4o` and `gpt4o-mini` stay until their shutdown.
  Read from OpenAI's model and deprecation pages on 2026-11-28, not called live.
- The OpenAI provider sends the length limit as `max_completion_tokens`. `max_tokens` is deprecated in the OpenAI
  SDK and not accepted by reasoning models, so `--model` with such a model failed. The `openai` extra now needs
  `openai>=1.45.0`, the first SDK with that parameter on chat completions. Grok keeps `max_tokens`. Not run live.
- The default provider failed without `--model`: `sonnet` pointed to `claude-sonnet-4-20250514`, which Anthropic
  retired on 2026-06-15 (requests answer 404); `haiku` and `opus` pointed to retired or unknown IDs as well. The
  aliases now mean `claude-haiku-5-5`, `claude-sonnet-5-5` and `claude-opus-5-5`, read from Anthropic's model and
  deprecation pages, not called live.
- The default Gemini alias `flash` pointed to `gemini-2.0-flash`, which Google shut down on 2026-06-01, so
  `--provider gemini` failed without `--model`. `flash` now means `gemini-3.8-flash` (stable) and `pro` means
  `gemini-3.1-pro-preview` (Google lists no stable Pro model). The `thinking` alias is gone: its ID
  `gemini-2.0-flash-thinking` is not on Google's model or deprecation pages. Checked on those pages, not live.
- On a phone the replay page scrolled sideways as a whole, because the scorecard table is wider than the screen. The
  tables that grow with the debate now scroll inside the page. Run `agora replay` again for an older transcript.
- A moderator intervention with square brackets lost them in the terminal (`[source: City budget]` was not shown), and
  one with something like `[/b]` stopped the running debate with an error. The text is now printed as it was written.
- The scorecard counted some claims wrongly as unsupported and missed others. A citation after the full stop
  (`Costs fell 40%. [source: City budget]`) and one with a full stop inside (`[source: U.S. Census]`) now count for
  their claim, and in a list one cited item no longer covers the items without a source. Numbers in the scorecard of
  an older transcript can change when it is rendered again.
- Without the `mcp` package, `agora mcp`, `--mcp-server` and their help said `pip install "agora-debate[mcp]"`, a
  name that is not on PyPI (the command failed, and anyone could register the name). They now say
  `pip install "mcp>=1.2"`, which works however agora was installed.
- A non-editable install (`pip install git+https://github.com/bernhardbrugger/agora`, later PyPI) found no presets,
  because they lived in a top-level `personas/` folder the wheel did not include. They now live in `agora/personas/`
  and ship as package data; a CI job builds the wheel, installs it outside the checkout and runs `agora presets`,
  `agora formats` and a dry-run debate.
- The moderator dropped every intervention whose text started with "None" ("None of you has said
  ..."); only a bare `NONE` now means no intervention.
- The consensus score matched position words inside other words; it now matches whole words.
- The terminal consensus meter truncated (46 %) while the saved report rounded (47 %); both round now.

## [0.4.0] - 2026-02-24

Includes everything that was briefly numbered 0.3.0 on the same day.

### Added
- Structured debate phases mapped to rounds: opening, rebuttal, cross-examination, closing.
- Active moderator: Socratic interventions when a debate stalls (`--no-interventions` turns them off)
  and an eight-section final synthesis.
- `--dynamic` and `--convergence`: skip to the closing round once the consensus threshold is met.
- Consensus trend across rounds; consensus weighs keyword overlap (60 %) and `POSITION:` polarity (40 %).
- Presets `ethics_panel`, `scientific_panel`, `legal_panel`, `medical_panel` (16 presets in total).

### Changed
- Every agent states a `POSITION:` sentence each round; token budget per turn raised from 1024 to 1500.
- Default rounds raised from 3 to 5; the existing presets were rewritten with fuller role descriptions.

### Fixed
- YAML escaping in four presets.

## [0.2.1] - 2026-02-19

### Added
- Providers for OpenAI, Google Gemini and xAI Grok besides Anthropic (`--provider`, optional extras).
- Presets `science_minds`, `world_leaders`, `product_design`, `crypto_council`.
- `python -m agora`.

### Fixed
- Python 3.9 compatibility (`Optional` instead of `X | None`) and UTF-8 reads of the README and presets.

## [0.2.0] - 2026-02-18

### Added
- Model selection (`--model`), live streaming panels (`--no-stream` to turn them off), consensus meter.
- Retries with backoff on rate limits; error handling for streaming, authentication and Ctrl+C.
- Presets `tech_legends`, `investment_legends`, `debate_club`; `CONTRIBUTING.md`.

## 0.1.0 - 2026-02-18

- First version: multi-agent debates on Anthropic models with presets and a Markdown report.
