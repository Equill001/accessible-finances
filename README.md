# Accessible Finances

A local, simulation-only research laboratory. It tests whether automated trading can produce real net value for people with disabilities and limited incomes, after every fee and cost. It uses pretend money only. Results are research data, not income and not financial advice.

Part of an ecosystem with Accessibility Core and Accessible Archive. It works on its own, and Core is optional.

## Open the Mac app

Build it once, from Terminal in this folder:

```bash
mac/build.sh
```

Then open it:

```bash
open "$HOME/Library/Application Support/Accessible Finances/Build/Accessible Finances.app"
```

The window uses white bold text on black and follows the interface size shared with Archive and Core (24 points by default). Focus starts on Record Next Observation. Tab moves through the buttons, the market source menu, and three reading areas: Market, Agents and Recent Records. Each action announces its result to VoiceOver.

### Keyboard shortcuts

**Lab menu**
- Record Next Observation: Command-R.
- Run Practice Series (all remaining practice data): Shift-Command-R.
- Keep Recording Live Prices (every minute while open): Command-L.
- New Agent: Command-N.
- Start Comparison (seven matched agents): Shift-Command-N.
- Agent Controls (start, pause or end one agent): Command-K.
- Talk with the Planner (set up an agent by conversation): Command-T.
- Pause All Agents, the emergency stop: Command-period. It is never disabled.
- Use Practice Data: Command-7. Use Live Public Prices: Command-8. Use Replayed Recordings: Command-9.
- Focus Market: Command-1. Focus Agents: Command-2. Focus Recent Records: Command-3.

**Experiment menu**
- New Experiment: Option-Command-N.
- Open Experiment: Command-O.
- Export Results: Command-E.
- Judge the Experiment: Command-J. Gives the verdict on the rules written before the experiment began.
- Running Costs: your electricity price, and whether the Mac stays awake only for the lab.
- Shadow Order Check: Shift-Command-J. Shows the orders a real bot would have sent. It sends nothing.
- Background Recorder: Command-B. This shows the recorder's status, with buttons to turn it on, pause, resume or turn off.
- Connect to Accessibility Core: paste the token from Core → Connect Accessible Finances.
- Replay a Recording, Check Accessibility Core and Connect to Accessibility Core have no shortcut.

**Household menu**
- Household Budget and Benefits: Shift-Command-H.

**Other menus**
- View: Command-equals is larger, Command-minus is smaller, and Command-0 resets the size.
- Speech: Shift-Command-S speaks a summary. Shift-Command-B speaks the daily briefing. Command-U speaks the focused area. Shift-Command-U stops speech. Personal Voice is supported.

### Your first experiment

1. Press Shift-Command-N. Keep the Fair value strategy and $25, or choose others, then choose Start Comparison.
2. Press Shift-Command-R to run the practice series.
3. Press Command-2 and read the Agents area. It starts with a plain summary. For each agent it says what it gained or lost after costs, whether it beat holding cash and the random no-skill control, and whether there were enough trades to tell skill from luck.

To run the real experiment, press Command-8 for live prices, start a fair-value comparison, then turn on the background recorder with Command-B. The hypothesis and how it will be judged are written in [EXPERIMENT_REGISTRY.md](EXPERIMENT_REGISTRY.md).

The practice data is synthetic and says nothing about real markets. Live public prices (Command-8) contact Coinbase and Kalshi without an account or key. The app asks your permission once each session before the first contact.

## Background recorder

The background recorder saves a live price observation every minute, or every 5, 15 or 60 minutes, into your current experiment. It works while you are signed in, even with the app closed. It is a standard macOS launch agent and is off until you turn it on (Command-B, then Turn On). Before switching it on, the app explains what it contacts. Nothing is recorded while the Mac sleeps or when less than 500 MB of disk space is free. Pause All (Command-period) also pauses it. Turning it off keeps everything already recorded.

Keep recorded experiments in the app's own folder, which is the default. macOS blocks background jobs from Documents, Desktop and Downloads.

Without the app:

```bash
/usr/bin/python3 lab.py recorder status
/usr/bin/python3 lab.py recorder pause
/usr/bin/python3 lab.py recorder uninstall
```

## Judging the experiment, with electricity counted

Press Command-J. The judge checks the fair-value comparison against the four rules in
[EXPERIMENT_REGISTRY.md](EXPERIMENT_REGISTRY.md):
- beat holding cash after all costs, including electricity;
- beat the coin-flip control;
- make at least 30 trades;
- beat cash in both halves of the collection.

The verdict is supported, not supported, or not enough data yet. Choose Speak Verdict to hear the whole result.

Electricity is estimated from the computer time each recording takes, which the background recorder
measures, at your price per kilowatt-hour. Set the price in Experiment → Running Costs; it starts at
18 cents, roughly the US average. If the Mac stays awake only for the lab, say so there, and that
power is charged too. The judge then answers the miner question: did the agent earn more than it cost to run?

## Shadow orders and replication

Press Shift-Command-J for the shadow order check. For every simulated trade, it rebuilds the exact
order a real bot would have sent at the moment it decided. It then checks three things:
- whether enough quantity was on offer;
- whether the quote was fresh;
- whether paper trading assumed a better or worse price than the one the agent saw.

Nothing is ever sent; the project has no order code.

Anyone can check results from an export:

```
python3 lab.py replay frames.jsonl --strategy fairvalue
```

```
python3 lab.py judge --source replay
```

The staged research plan, from paper money to any real money, is in
[RESEARCH_PROTOCOL.md](RESEARCH_PROTOCOL.md).

## Talk with the Planner

Press Command-T. The Planner asks up to six short questions, in plain words:
- which markets;
- how you feel about risk;
- how much pretend money;
- the most it may lose before stopping;
- practice or live prices;
- and, if you choose to say, whether you receive SSI, SSDI, Medicaid or have an ABLE account.

Type or dictate answers. Say explain to hear what anything means, go back to change your last answer, or start over.

Before anything starts, the Planner reads back exactly what the agent will do, what it costs and how it can lose. The agent starts only after you check "I understand" and choose Start Agent. The full consent text and the conversation are saved with the agent's records.

If Ollama is running on this Mac, a local AI model may answer your questions and help read unclear answers. It always says when it did. The lab's own rules check everything the AI reads, and they always write the final summary. Nothing is sent over the internet.

## Household budget and benefits

Press Shift-Command-H. Download a CSV statement from your bank's website, then choose Import Bank Statement. Importing the same file twice is safe. Afterwards the window reads back the largest amounts in and out, so you can check the signs.

The monthly summary covers:
- money in and money out;
- benefit payments;
- spending by category;
- your budgets;
- changes from the previous month;
- charges that repeat each month.

Benefits Settings records whether you receive SSI, SSDI or Medicaid, or have an ABLE account. The Benefits Check then explains the limits that matter, using SSA's 2026 figures:
- the SSI resource limit, $2,000;
- SSDI's work limit, $1,690 a month, or $2,830 if blind;
- ABLE accounts: $20,000 a year can go in, and the first $100,000 is not counted by SSI.

If you enter the amounts, it also says how much room you have under the limits. Household data is stored separately and never appears in experiment exports. It is general information, not legal advice.

## Spoken briefing and notifications

Shift-Command-B speaks a briefing: what the recorder did in the last 24 hours, how each live agent is doing, and anything that needs your attention.

While the background recorder is on, macOS notifications tell you right away about:
- repeated recording failures;
- recovery after failures;
- an agent reaching its loss limit.

A short daily briefing arrives after 9 AM. Turn notifications off in the Background Recorder window, Command-B. The first notification may ask permission for Script Editor, which delivers them.

## Command-line recovery interface

Everything the app does is also available without the app. Use this if the app will not open:

```bash
/usr/bin/python3 lab.py status
/usr/bin/python3 lab.py pause-all
/usr/bin/python3 lab.py --help
```

## For developers

- Start with [DEVELOPMENT_HANDOFF.md](DEVELOPMENT_HANDOFF.md). The engineering rules are in [CLAUDE.md](CLAUDE.md) and [AGENTS.md](AGENTS.md), and the full vision is in [MASTER_PROJECT_CHARTER.md](MASTER_PROJECT_CHARTER.md).
- Run the Python tests with `/usr/bin/python3 -m unittest discover -s tests -v`.
- Run the Mac app smoke test with `mac/test.sh`.

## License

Accessible Finances is free software under the GNU General Public License, version 3 ([LICENSE](LICENSE)). Anyone may use, study, change and share it. Changed versions that are shared must also be GPL-3.0, with their source code. The Mac appearance files in `mac/` come from Accessibility Core under the MIT license, and that notice is kept in [mac/LICENSE-MIT-Accessibility-Core.txt](mac/LICENSE-MIT-Accessibility-Core.txt).
