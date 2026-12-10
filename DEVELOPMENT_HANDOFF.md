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
| **Background recorder**: launch agent `org.accessible-finances.recorder` running `recorder run-once` every 60–3,600 s. It has a pause file, a 500 MB free-disk floor, an exclusive lock, a status file and a rotated log, and copies its own engine so it never needs the Documents folder. Pause All also pauses it. App window on Command-B | **New**. `run-once` verified with real feeds; install and remove tested with a fake launchctl only, **not yet installed on this Mac** | `finance_lab/recorder.py` |
| Tests: 60 Python tests passing on `/usr/bin/python3` 3.9.6 and Python 3.15, plus `mac/test.sh` app smoke test | New | `tests/`, `mac/SmokeTest.swift` |

## Audit and additions, 2026-12-10 (branch `claude/audit-evaluation`)

A second Claude Code session (cloud thread, Opus 5.5) audited the code and added:

- **Evaluation against E1's pre-registered criteria** (`finance_lab/evaluate.py`, `lab.py evaluate`).
  For each strategy agent it checks: above cash, above the matching random control, at least 30
  trades, same sign in both halves. It also runs a **random-entry null** (by default 20 random
  agents with different seeds on the same recorded frames and costs), reports a **cost-doubling
  sensitivity**, counts **data gaps** over five minutes, and tallies the agent's **reasons for
  waiting**. It never changes the experiment.
- **Export Results now writes `evaluation.txt`** as a fifth file (10 random controls), so the app
  gives the evaluation without Terminal. The app's export announcement now says five files.
- **`replay --strategy`**, defaulting to `fairvalue`, so recordings can be replayed for E1.
  Before this, replay always used momentum.
- **Agent seed in config**: `engine` uses `config["seed"]` when present (else the agent id) for the
  random rule. Existing agents are unchanged.
- **Recorder stall warning**: `recorder status` warns when no attempt ran for three intervals
  (at least ten minutes) while installed and not paused.
- **Summary pairing fix**: the plain summary compared the both-markets agent with the prediction
  random control. It now uses the same pairing as the evaluation, and that agent has no control.
- **Simulation-only guard tests** (`tests/test_safety.py`): fail if code gains order endpoints,
  credential names, authorization headers, write requests, or market URLs other than the two
  public read-only feeds.
- Tests: 69 passing on Python 3.9 and 3.13 (Linux). The Swift change is one announcement string
  and was **not compiled** in this session; run `mac/test.sh` on the Mac to confirm.

Audit notes with no code change: fee formula, lognormal fair-chance formula, volatility units,
settlement, loss floor and stale-quote rules all read correctly. Live feeds could not be reached
from the audit environment, so live parsing was not re-checked against today's Kalshi format.

## First results (synthetic data, not evidence)

On the synthetic series with $25 per agent, momentum lost money in every cohort that traded.
Bitcoin-only lost about 7% after $1.60 in fees. The prediction cohorts lost almost all of their
capital buying after up-ticks in a jumpy series with 3-cent spreads. Cash stayed at $25.00, and
passive Bitcoin lost 0.9%. This shows the cost model works. It says nothing about real markets.

## Not implemented yet (in suggested order)

1. **VoiceOver walk-through of the Mac app by the project director.** Report any control that
   is hard to find, hear or understand. The app has not yet been checked on screen.
2. **Start experiment E1** ([EXPERIMENT_REGISTRY.md](EXPERIMENT_REGISTRY.md)). Choose live prices
   (Command-8), start a fair-value comparison (Shift-Command-N), then turn on the recorder (Command-B).
   After a few days, export and evaluate it against the pre-registered criteria.
3. **Statistical controls**: random-entry null, split-half sign check and cost sensitivity are now
   in `evaluate`. Still to add: block-permutation tests across several strategies, and noise
   injection (methods from Cody Hurst's Strategy Lab, see the license note below).
3b. **App button for Evaluate** (the evaluation is reachable through Export today).
4. More strategies, including human-described hypotheses turned into rules (charter section 13).
5. Accessibility Core adapter beyond discovery (shared model and speech settings).
6. Personal finance, benefits (SSI, SSDI, ABLE), and other assets: charter phases 2 and later.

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
cd "$HOME/Documents/Codex projects /Vibe coding - File Vault /accessible-finances"
git switch claude/restore-market-data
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
/usr/bin/python3 lab.py evaluate --source live
```

The default experiment file is `~/Library/Application Support/Accessible Finances/Experiments/First experiment.sqlite3`.
