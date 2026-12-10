# Research protocol: an accessible, consent-first trading research lab

Version 1, drafted 2026-12-10. Status: draft for the project director to review. It has not been posted
or registered anywhere yet.

Author: [project director's name]. Software: Accessible Finances, GPL-3.0.

This document is written to be read with a screen reader. It uses headings and lists, not tables.

## 1. Plain summary

People with disabilities and people with low incomes are often sold trading tools that promise easy
money. Most of those promises are false, and the tools are rarely usable with a screen reader. This
project asks a narrower, honest question. Can a small, transparent, accessible trading agent earn more
than it costs, after every fee and the electricity it uses? If so, can that be checked by anyone?

The study moves in stages. Paper money comes first, then a check of how realistic the paper fills are,
and only later, with separate approval, tiny amounts of real money. Each stage has a gate written in
advance. A "no" at any stage is a valid result and will be published.

## 2. Background

- Prediction markets such as Kalshi list contracts that pay $1 if an event happens, for example "Bitcoin
  above a set price at 3 p.m.". Their prices can be compared with a fair chance worked out from how much
  Bitcoin's price usually moves.
- If the market price strays from that fair chance by more than the trading fee, a careful agent might
  profit. Fees, price gaps and luck usually erase such edges, so the default expectation is no.
- Earlier accessible trading work, Cody Hurst's Accessible Trade Terminal, found that most automated
  strategies fail. This project builds on that finding rather than ignoring it.
- The accessibility contribution stands on its own: a lab that is fully usable with VoiceOver and
  keyboard, explains every risk in plain language, and records informed consent before any agent starts.

## 3. Research questions

1. **Edge (experiment E1).** Does the fair-value strategy beat holding cash and a coin-flip control after
   all costs, including electricity, on live public prices? This is pre-registered in
   [EXPERIMENT_REGISTRY.md](EXPERIMENT_REGISTRY.md).
2. **Realism.** Are paper results realistic? Measured by the shadow order check: displayed depth, quote
   freshness, and the gap between the price the agent saw and the price paper trading assumed.
3. **Replication (E2).** If E1 is supported, does the result hold on a fresh, later period with the code
   frozen?
4. **Accessibility and consent (later, separate study).** Can blind and low-vision users understand the
   risks and set up an agent on their own? This needs ethics review before anyone else takes part; see
   section 9.

## 4. Stages and gates

Each stage begins only when the one before it passes its gate. Gates are fixed here, before results.

### Stage 1: paper experiment E1

- What runs: `compare --strategy fairvalue` on live prices, recorded every minute by the background recorder.
- Primary outcome: the verdict from `lab.py judge` (Command-J in the app), on the four rules in the registry.
- Gate to stage 2: verdict "supported".
- If "not supported": publish the negative result (section 8) and stop the trading research there.
  The accessibility work can continue.

### Stage 1b: replication E2

- Register E2 as a new entry, before its data, with the git commit of the frozen code.
- Same rules as E1, on a period that starts after E1 ends.
- Sample size: before registering E2, use E1's measured spread per closed trade. The judge's precision
  line gives the number of closed trades needed to tell an edge from luck at two standard errors. E2's
  minimum is that number, or 400 closed trades, whichever is larger. 400 is the number needed for a
  5-cent edge.
- Also measure how many trades per day E1 made, and state E2's expected duration when registering it.
  E2 may take months.
- Gate to stage 2: E2 supported on its own data.

### Stage 2: shadow orders

- What runs: `lab.py shadow` (Shift-Command-J) on E1 and E2. It rebuilds each order a real bot would
  have sent, at the moment it decided, and sends nothing. The project contains no code that can send
  an order.
- Proposed gate, for the director to confirm before posting:
  - at least 90 percent of orders had enough displayed quantity;
  - at least 95 percent of orders were decided on a quote under two minutes old;
  - after subtracting the total price gap, where paper was more favorable than the price seen, the
    agent still beats cash.
- Known limit: shadow orders show what was on the screen, not whether a real order would have been
  filled. Only stage 3 can test that.

### Stage 3: tiny real money, approved trade by trade

This stage is not built. It needs the project director's separate written authorization, and a review
of the code that would place orders. The charter requires both.

Conditions, all required:
- **Benefits.** A free benefits counselor reviews the plan first, through a WIPA program. SSI counts money
  in a trading account, and any gains, toward the $2,000 resource limit on the first of each month.
- **A separate account,** opened by the director, holding at most $50 the director can afford to lose.
- **Trade-only keys:** withdrawals disabled, stored in the macOS Keychain, never in files.
- **Approval per trade.** The director approves every order, with VoiceOver reading the full ticket first.
- **Stopping.** Stop at a 50 percent loss of the stage-3 money, or after 60 days, whichever comes first.
- **Records** kept for taxes. Both exchanges report to the IRS.

Outcome: the difference between real fills and the matching paper fills. The purpose is to learn,
not to earn.

### Stage 4: small automatic trading

Only if stage 3's real fills match paper within the shadow gap. Hard limits on daily loss and trade
size, and the same emergency stop. This stage gets its own registration and review.

## 5. Analysis plan

- **Primary analysis:** the E1 verdict. Its four rules are computed exactly as the registry note of
  2026-12-10 describes. Nothing else changes the verdict.
- **Primary agent:** only the fair-value prediction agent. The Bitcoin and both-markets fair-value
  agents are reported as exploratory.
- **Reported alongside, for information:**
  - net dollars and percent;
  - fees, spread and slippage;
  - electricity;
  - the number of closed trades, the average result per contract, and its standard error;
  - the shadow check.
- **Sleep gaps:** time with no observations stays in the time-based halves. It is not filled in.
- **Ideas tried:** every strategy and setting that was run is listed, so readers can judge how many
  attempts preceded any success.
- **Deviations:** recorded as dated notes in the registry, never by editing an entry.

## 6. Data and privacy

- All data stays on the director's Mac. The research uses only public market prices and the lab's
  simulated records.
- Household budget and benefits data are never part of the research or its exports. They live in a
  separate file.
- Before any raw price data is shared, check the Kalshi and Coinbase terms of use. If they restrict
  sharing, publish the recorder instead, so others can collect their own data.

## 7. Replication package

What will be published with the paper:
- **The code:** a tagged release on GitHub under GPL-3.0, archived on Zenodo for a permanent DOI.
- **The registrations:** this protocol and the registry, posted on OSF before E2's data, with their timestamps.
- **The results:** the export from `lab.py export`: agents.csv, records.csv, report.txt and, if the
  terms allow, frames.jsonl.

How another person checks the numbers, using only the built-in Python on a Mac:

```
python3 lab.py --database check.sqlite3 replay frames.jsonl --strategy fairvalue
```

```
python3 lab.py --database check.sqlite3 judge --source replay
```

```
python3 lab.py --database check.sqlite3 shadow --source replay
```

The project's tests confirm that a live run, exported and replayed, gives exactly the same verdict
text. Electricity depends on the price per kilowatt-hour, so state it when comparing.

To collect fresh data instead, run the background recorder, then `compare --strategy fairvalue`,
and judge after the same period.

## 8. Publishing

- Two possible papers:
  - the trading result, whatever it is;
  - the accessible, consent-first design. A natural venue for the design paper is the ACM ASSETS
    conference on accessibility.
- Preprints: SSRN, or OSF Preprints. arXiv's quantitative finance section needs an endorsement from an
  existing author.
- Outline:
  1. Question and motivation.
  2. Related work.
  3. Method and the pre-registered rules.
  4. Data.
  5. Results, negative ones included.
  6. Shadow-check realism.
  7. Limitations.
  8. Accessibility design.
  9. Replication instructions.
- The paper itself must be accessible: a tagged PDF, headings, alternative text for every chart, and
  each chart's numbers also given in the text.
- Never describe the result as income or a promise. State plainly that past simulated results do not
  predict real ones.

## 9. Ethics and law

- **Self-experiment:** stages 1 to 3 involve only the director's own time, and later the director's own
  money. A self-experiment like this usually needs no ethics board review.
- **Other people:** recruiting anyone else, especially disabled or low-income participants, needs ethics
  board (IRB) approval and formal consent. A university partner can provide this.
- **Legal advice first:** trading for others, managing their money, or selling trading advice can
  require registration, for example as a commodity trading advisor for event contracts. Free
  open-source software that people run for themselves is a different situation. Get legal advice
  before going beyond the director's own money.
- **No financial advice:** the software and paper give no personal financial advice.

## 10. Known weaknesses

- Weaknesses from the registry:
  - the model ignores drift and fat tails;
  - Kalshi settles on the CF Benchmarks BRTI index, not Coinbase;
  - fees are taker fees only.
- Paper fills happen at the next observation, about a minute after a decision. The shadow check measures
  the effect, but cannot remove it.
- One Mac, one connection, one period: a narrow sample. Replication by others is the remedy.
- The developer and the researcher are the same team. Pre-registration and public replication are the
  safeguards.

## 11. Checklist before posting to OSF

1. The director reads this protocol and confirms or changes the stage-2 gate numbers.
2. Fill in the author name.
3. Create a free OSF project, and upload this file and EXPERIMENT_REGISTRY.md as a registration.
4. Record the OSF link and the current git commit in a dated note in the registry.
5. Then start E1's live collection.
