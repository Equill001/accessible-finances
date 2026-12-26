# Development handoff

Last updated 2026-12-10 by Claude Code (Opus 5.5), taking over from OpenAI Codex.
Read this first when resuming with any coding assistant. The full vision is in
[MASTER_PROJECT_CHARTER.md](MASTER_PROJECT_CHARTER.md).

## Primary purpose

Accessible Finances is meant to work as a **disability accommodation**: a local, accessible
"financial helper" running on an ordinary Mac, instead of a cryptocurrency miner. It is meant
to help disabled and low-income people become more independent and financially stable. Whether
automation can actually produce net value is the open research question. Judge features by
whether they increase the user's independent control and give honest, cost-inclusive answers.

## State when Claude Code took over

- Git repository with **no commits**. Everything was uncommitted. It is now preserved as
  commit `902b328` on `main`, unchanged.
- `lab.py` (CLI) imported `finance_lab.markets` and called `Lab.pause_all()`. **Neither existed**,
  so the CLI could not start. No copy was found anywhere on the Mac, and no Codex logs were saved.
- `mac/`, `scripts/` and `fixtures/` were **empty folders**. `lab.py`'s docstring mentions an AppKit
  app bridge, but no Mac app source exists.
- Tests covered only the optional Accessibility Core discovery probe.
- Cody Hurst's Accessible Trade Terminal was cloned into `third_party/research/` (git-ignored).

## What is implemented and verified (branch `claude/restore-market-data`)

| Area | Status | Where |
| --- | --- | --- |
| Paper engine: USD wallets, fees, spread, slippage, depth limits, loss limits, drawdown, operating cost, duplicate and out-of-order protection, SQLite ledger | Working (Codex) | `finance_lab/engine.py` |
| **Prediction-contract settlement** (YES pays $1 or $0, no trading fee) | **New**. Before this, closed contracts were marked at $0 forever, which overstated losses | `engine.settle` |
| **Stale-quote rejection** for live and replay data (over 2 minutes old) | New | `engine.validate` |
| **Emergency pause of every agent** (`pause-all`) | New | `Lab.pause_all` |
| **Synthetic offline series**: 48 frames, hourly contracts that roll over and settle | New. Demonstration only, not evidence | `markets.fixture_frames` |
| **Live public data**: Coinbase BTC-USD level-1 book plus Kalshi `KXBTCD` contracts, with no account or keys | New. One real observation verified 2026-12-10 | `markets.live_frame` |
| **Settlement lookup** for held live contracts (Kalshi `finalized` result) | New, tested offline only. No live contract has settled in a run yet | `markets.kalshi_settlements` |
| **Replay** of recorded live frames (for example an export's `frames.jsonl`) | New | `markets.replay_frames` |
| Seven matched cohorts (crypto, prediction, crypto-informed, prediction-informed, hybrid, cash, passive) | Working | `engine.COHORTS` |
| CSV, JSONL and plain-text export that never overwrites | Working | `Lab.export` |
| Optional Accessibility Core discovery (read-only, fails closed) | Working (Codex) | `finance_lab/core.py` |
| **Accessible Mac app** (AppKit, VoiceOver labels, shortcuts for every command, announcements, shared Archive/Core size, Personal Voice speech, live-price consent each session, timed live recording while open, experiments, export, replay, Core check) | **New**. Smoke test passes; on-screen VoiceOver walk-through still pending | `mac/` |
| CLI additions: `tick --count`, `create --max-loss-pct --start` | New | `lab.py` |
| **Fair-value cross-market strategy** (driftless lognormal fair chance from recorded Bitcoin volatility vs Kalshi YES price; reasoning saved in each decision record) | **New** | `engine.fairvalue_rule` |
| **Random no-skill control** (reproducible coin flip, same costs) | **New** | `engine.random_rule` |
| **`compare --strategy fairvalue`**: 3 fair-value agents, 2 random controls, cash and Bitcoin benchmarks. The app's Start Comparison now defaults to it | **New** | `engine.FAIR_PLAN`, `mac/` |
| **Engine `paper-v2`**: Kalshi's published taker fee formula. Older agents keep `paper-v1` fees | **New** | `engine.fee` |
| **Plain-language summary** at the top of the Agents area: net result, costs, comparison with cash and the random control, and a warning when there are too few trades | **New** | `lab.summary_text` |
| License: GPL-3.0 | **New** | `LICENSE` |
| **Planner** (Command-T): deterministic plain-language conversation; optional local Ollama answers questions and reads unclear answers (validated, always pointed out); consent summary written by rules; agent starts only after "I understand"; consent text, SHA-256 and conversation recorded as a `consent` record | **New** | `finance_lab/planner.py`, `mac/PlannerWindow.swift` |
| **Household** (Shift-Command-H): separate DB `Household/household.sqlite3`; CSV statement import with duplicate protection, categories and owner rules, monthly summary, budgets, repeating charges; benefits check with SSA 2026 figures (verified 2026-12-10 on ssa.gov) | **New** | `finance_lab/household.py`, `mac/HouseholdWindow.swift` |
| **Experiment judge** (Command-J, `lab.py judge`): E1's four registered criteria, a verdict, halves split at the time midpoint; **electricity** from recorder-measured CPU seconds × watts × price, plus optional keep-awake watts, charged in full to each agent; `lab.py costs`, Running Costs sheet | **New** | `finance_lab/judge.py` |
| **Shadow order check** (Shift-Command-J, `lab.py shadow`): rebuilds each fill's order from the quote seen at decision time; depth, quote age, price gap paper versus seen; no network or order code (tested). **Precision** line in the judge: closed trades, mean and standard error per contract, trades needed. **`replay --strategy fairvalue`** for replication; a live run exported and replayed gives identical judge text (tested). **RESEARCH_PROTOCOL.md**: staged plan, gates, analysis, replication, ethics | **New** | `finance_lab/shadow.py`, `finance_lab/judge.py`, `RESEARCH_PROTOCOL.md` |
| **Spoken briefing** (Shift-Command-B) and recorder notifications: repeated failures, recovery, loss-limit pauses, daily briefing; can be turned off | **New** | `finance_lab/briefing.py` |
| **Core activity connection** (`lab.py core connect/disconnect`, activity reports): built by the Archive and Core session, commit 2516d1c. App menu item Connect to Accessibility Core added here | **New** | `finance_lab/core.py`, `mac/FinanceWindow.swift` |
| **Background recorder**: launch agent `org.accessible-finances.recorder` running `recorder run-once` every 60–3,600 s. It has a pause file, a 500 MB free-disk floor, an exclusive lock, a status file and a rotated log, and copies its own engine so it never needs the Documents folder. Pause All also pauses it. App window on Command-B | **New**. `run-once` verified with real feeds; install and remove tested with a fake launchctl only, **not yet installed on this Mac** | `finance_lab/recorder.py` |
| Tests: 103 Python tests passing on `/usr/bin/python3` 3.9.6 and Python 3.15, plus `mac/test.sh` app smoke test | New | `tests/`, `mac/SmokeTest.swift` |

## First results (synthetic data, not evidence)

On the synthetic series with $25 per agent, momentum lost money in every cohort that traded.
Bitcoin-only lost about 7% after $1.60 in fees. The prediction cohorts lost almost all of their
capital buying after up-ticks in a jumpy series with 3-cent spreads. Cash stayed at $25.00, and
passive Bitcoin lost 0.9%. This shows the cost model works. It says nothing about real markets.

## Not implemented yet (in suggested order)

1. **VoiceOver walk-through of the Mac app by the project director.** Report any control that
   is hard to find, hear or understand. The app has not yet been checked on screen.
2. **Experiment E1 is running** (started 2026-12-11 07:40 UTC; see [EXPERIMENT_REGISTRY.md](EXPERIMENT_REGISTRY.md)).
   Let it collect for several days, then read the verdict with `lab.py judge` (Command-J).
3. **Statistical controls**: the judge now covers the registered criteria, split halves, electricity
   and precision. Still to add: a random-entry null across many seeds and noise injection (methods
   from Cody Hurst's Strategy Lab, see the license note below).
4. More strategies, including human-described hypotheses turned into rules (charter section 13).
   Describing a strategy in words (Command-D) exists; turning those descriptions into tested rules is next.
5. Core stage 2: ask Core which AI model to use (`models.route`) once Core offers it; until then the
   Planner picks from its own preference list or `ACCESSIBLE_FINANCES_MODEL`.
6. Household: encrypt the household database at rest, recurring-bill reminders, a benefits-aware
   savings plan. OFX and QFX statement import was added on 2026-12-14 and corrected on
   2026-12-26 after review: unnamed transactions are kept, switching between CSV and OFX does not double
   matching purchases, and files with several accounts, another currency or bank corrections are refused
   before anything is saved (113 tests pass in the cloud; still to test on the Mac with a real bank
   download). Limit: a purchase whose wording differs between the CSV and OFX files is counted twice. Update `household.RULES` each January.

## Decisions made this session

- The Mac app follows Accessibility Core's pattern: Swift AppKit, `ArchiveAppearance` copied
  from Core (MIT), speech adapted from Core, and the bundled `lab.py` run with
  `/usr/bin/python3 -I -B`. All accounting stays in Python, and the app only displays and asks.
- Pause All (Command-period) is never disabled. It also stops timed live recording.
- Live recording inside the app runs only while the app is open. The background recorder is the
  supported way to collect data with the app closed.
- The recorder writes state to `~/Library/Application Support/Accessible Finances/Recorder`.
  Each install copies `lab.py` and `finance_lab` to `Recorder/engine`, so reinstall after updating the code.
- A pause file, not unloading the agent, is how Pause All stops the recorder. It is instant and reversible.

- Kept Codex's architecture (Python standard library, SQLite, Decimal arithmetic). No new dependencies.
- Live data needs **both** `--allow-spot` and `--allow-prediction`, because a frame pairs the two
  markets. Without them, nothing contacts the network.
- The quote time is the *local receipt time*. The exchange's own timestamp is kept as
  `exchange_time` for audit, which avoids false "future quote" errors from clock skew.
- The Kalshi contract chosen is the soonest-closing `KXBTCD` contract with a two-sided quote and at
  least 10 minutes left, nearest even odds, with ties broken by ticker. This choice is deterministic.

## Needs the project director's input

- License: **decided 2026-12-10, GPL-3.0** (`LICENSE`). Cody Hurst's GPL-3.0 code may now be
  reused with attribution in THIRD_PARTY_RESEARCH.md. The MIT notice for files copied from Core is kept.
- Real money: the director wants to try small real amounts **only if** the paper experiment shows
  net value. That needs a separate security, legal and research review before any code is written.
- Feedback from a VoiceOver walk-through of the Mac app.

## Resume commands

```bash
cd "$HOME/Documents/Codex projects/Vibe coding - File Vault /accessible-finances"
git switch main
/usr/bin/python3 -m unittest discover -s tests -v
mac/test.sh
mac/build.sh
open "$HOME/Library/Application Support/Accessible Finances/Build/Accessible Finances.app"
/usr/bin/python3 lab.py compare --capital 25
/usr/bin/python3 lab.py tick
/usr/bin/python3 lab.py status
/usr/bin/python3 lab.py tick --source live --allow-spot --allow-prediction
/usr/bin/python3 lab.py pause-all
/usr/bin/python3 lab.py recorder status
```

The default experiment file is `~/Library/Application Support/Accessible Finances/Experiments/First experiment.sqlite3`.

## Notes added 2026-12-10 (director's goals)

- Purpose, in the director's words: a crypto trading bot that is easy for people with disabilities to
  use, to build financial safety nets and make informed, consensual decisions about their own money.
  It is a disability accommodation for independence.
- The director also wants crypto prediction markets and, later, other kinds of betting markets.
  The charter keeps sports betting disabled; any new market type should be proposed and approved
  separately, simulation-only first.
- New this round: Describe a Strategy window (Command-D), monthly benefits
  reminder (set per user in the private household file, never in the repo), method section draft in paper/METHODS.md, GitHub repository made public
  (github.com/Equill001/accessible-finances). As of 2026-12-11, main and claude/restore-market-data are the same commit.

## Notes added 2026-12-12 (housekeeping)

- The director's standing rule: these apps are disability accommodations. Work should run in the
  background and ask the director for as little as possible. Old audits and branches may be deleted.
- Branch `claude/audit-evaluation` is superseded and can be deleted by any session that can push.
  Its guard test and recorder stall warning are on main, and `judge.py` replaced its `evaluate.py`.
  The cloud session that tried could not delete branches through its proxy.
- `tests/test_core.py` now falls back to `/tmp` when `/private/tmp` does not exist, so the
  Finances-to-Core activity test also runs on Linux. All 106 tests pass there with Core checked out beside Finances.
- The project folder was renamed on 2026-12-10 to remove the trailing space after "Codex projects".
  Reinstall the background recorder after updating the code, because it runs its own copy.

## Notes copied from the Mac snapshot (pull request 3), added 2026-12-23

- E1 has a recording gap of 46 hours, 34 minutes and 18 seconds. The recorder's login job was found
  unloaded, and with the director's approval recording resumed on 2026-12-14 at 04:48:20 UTC in the
  same database. No observations were filled in. See EXPERIMENT_REGISTRY.md.
- These notes, and a test for how the Planner reads market names, are the only parts taken from pull
  request 3. Its risk guardrails, separate Budget app, Planner storage change and Core pairing change
  are not included, because each needs more work first.
