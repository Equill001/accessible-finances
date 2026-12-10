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
- Pause All Agents, the emergency stop: Command-period. It is never disabled.
- Use Practice Data: Command-7. Use Live Public Prices: Command-8. Use Replayed Recordings: Command-9.
- Focus Market: Command-1. Focus Agents: Command-2. Focus Recent Records: Command-3.

**Experiment menu**
- New Experiment: Option-Command-N.
- Open Experiment: Command-O.
- Export Results: Command-E.
- Background Recorder: Command-B. This shows the recorder's status, with buttons to turn it on, pause, resume or turn off.
- Replay a Recording, and Check Accessibility Core, have no shortcut.

**Other menus**
- View: Command-equals is larger, Command-minus is smaller, and Command-0 resets the size.
- Speech: Shift-Command-S speaks a summary. Command-U speaks the focused area. Shift-Command-U stops speech. Personal Voice is supported.

### Your first experiment

1. Press Shift-Command-N, keep $25 or type another amount, and choose Start Comparison.
2. Press Shift-Command-R to run the practice series.
3. Press Command-2 and read the Agents area. Compare each trading group with the two benchmarks: holding cash and holding Bitcoin.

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
