# Method (draft)

Draft 1, written 2026-12-10 from the research protocol, the experiment registry and the code at that date.
Status: draft for the project director to review. No live data had been collected when it was written,
so it describes what will be done. Change the verbs to the past tense once the study has run.

Author: [project director's name]. Software: Accessible Finances, GPL-3.0,
https://github.com/Equill001/accessible-finances.

This section is written to be read with a screen reader. It uses headings and lists, not tables.

## 3.1 Design

This is a pre-registered, single-site study of paper trading on live public prices. Simulated agents
trade with pretend money, and the study compares a strategy with two benchmarks that face identical
costs:
- a no-skill control that trades at random;
- holding cash.

The primary experiment, E1, and its decision rules were registered in the project's public
experiment registry on 2026-12-10, before any live data was collected. Clarifying notes were added the
same day, also before data. Each says how a rule is computed and changes no rule. The registry is
kept under version control, so every change has a timestamp.

The study is staged. Stage 1 is the paper experiment E1, followed by a replication, E2, on a later and
separate period with the code frozen. Stage 2 is a shadow-order realism check. A third stage, with tiny
amounts of real money, is described in the protocol but is not built and is outside this paper. Each
stage has a gate fixed in advance, and a negative result at any stage is reported.

## 3.2 Markets and data

- **Prediction market.** Kalshi's Bitcoin "above the strike" event contracts (series KXBTCD). Each
  contract pays $1 if Bitcoin is above a stated price at a stated time, and nothing otherwise.
- **Spot market.** Bitcoin against the US dollar on Coinbase.
- **Collection.** A background recorder reads both public price feeds about once a minute while the
  computer is awake, and stores each reading as an "observation" in a local SQLite database. Each
  observation holds the bid, the ask, the displayed size at each, and the time. No account, key or
  login is used. The software contains no code that can send an order.
- **Gaps.** Missing minutes, for example while the computer sleeps, are not filled in. They reduce the
  number of observations, and the number recorded is reported.

## 3.3 Agents

Each E1 comparison starts seven agents with $25 of pretend money each:
1. fair-value, prediction contracts only (the primary agent);
2. fair-value, Bitcoin only;
3. fair-value, both markets;
4. random control, prediction contracts;
5. random control, Bitcoin;
6. holding cash;
7. holding Bitcoin.

All agents see the same observations and pay the same costs.

## 3.4 The fair-value rule

The fair chance that a contract settles YES comes from a driftless lognormal model:
- volatility is the root-mean-square of log returns per square-root second, from up to six hours of
  recorded Bitcoin mid prices, with at least ten returns required;
- with spot price S, strike K, volatility sigma and T seconds left, the spread is s = sigma × square
  root of T, and the fair chance is N(d), where d = (ln(S/K) − s²/2) / s and N is the standard normal
  distribution.

The trading rules were fixed before data:
- buy YES when the fair chance exceeds the ask by more than the fee plus 2 cents;
- sell when the bid exceeds the fair chance by the same margin;
- make no new purchases in the last 15 minutes before a contract closes.

The model is deliberately simple. Its known weaknesses are listed in section 3.9.

## 3.5 Controls

- **Random control.** At each observation, for each market, it trades with probability 0.15. It buys
  if it holds nothing and sells if it holds a position. The coin flip comes from a hash of the agent's
  number, the observation time and the market, so a replay gives exactly the same flips. It pays every
  cost the fair-value agent pays.
- **Holding cash** does nothing and is the baseline for "earning more than it costs".

## 3.6 Execution and costs (engine paper-v2)

- **Fill timing.** A decision made on one observation is filled at the next observation, about a
  minute later, at that observation's ask for a buy or bid for a sell. This avoids using a price the
  agent could not have acted on.
- **Stale quotes.** If the next observation is more than 120 seconds after the decision, the order
  is rejected.
- **Kalshi fees.** The published taker formula, 0.07 × contracts × price × (1 − price), per trade.
- **Coinbase fees.** 0.6 percent of the trade's value.
- **Spread and slippage.** Recorded separately for each trade, so their share of costs can be
  reported.
- **Electricity.** The recorder logs the computer time each observation uses. Cost is computer time ×
  10 watts × the owner's electricity price per kilowatt-hour, plus an optional allowance for keeping
  the computer awake only for the lab. Each agent is charged the full amount.
- **Arithmetic.** Money is computed with exact decimals, not floating point.

## 3.7 Outcomes and decision rule

The primary outcome is a three-way verdict from the lab's `judge` command: supported, not supported,
or not enough data yet. E1 is supported only if all four registered criteria hold:
1. the fair-value prediction agent ends above holding cash after all costs, electricity included;
2. it ends above the random prediction control in the same comparison;
3. it completes at least 30 trades;
4. its gain over holding cash is positive in both halves of the collection period, split at the
   midpoint in time, with half the electricity charged to each half.

Once there are 30 or more trades, any failed criterion gives "not supported". Results are reported in
dollars and percent.

Two secondary measures are reported for information only and never change the verdict:
- **Precision.** The number of closed trades, the average result per contract, its standard error,
  and the number of trades needed to tell an edge of that size from luck at two standard errors. The
  number is (2 × 0.5 / edge)², for example 400 trades for a 5-cent edge.
- **Shadow-order realism.** For each paper fill, the order a real bot would have sent is rebuilt from
  the observation it was decided on, and nothing is sent. The check reports:
  - whether enough quantity was displayed;
  - whether the quote was under two minutes old;
  - the gap between the price seen and the price paper trading assumed.
  A positive gap means paper trading was pessimistic.

## 3.8 Replication

E2 is registered as a new entry before its data, with the git commit of the frozen code. Its minimum
size is the larger of 400 closed trades and the number the E1 precision line calls for. Its expected
duration is stated when it is registered.

Anyone can check the published numbers with only the Python built into a Mac:
- replay the exported observations (`replay --strategy fairvalue`);
- run `judge`;
- run `shadow`.

The project's automated tests confirm that a live run, once exported and replayed, gives exactly the
same verdict text.

## 3.9 Threats to validity

- **Model.** It ignores drift and fat tails. Kalshi settles on the CF Benchmarks Bitcoin index, not on
  Coinbase prices.
- **Fees.** Only taker fees are modeled.
- **Fills.** Paper fills assume the displayed size was available. The shadow check measures what was
  displayed, not whether a real order would have filled. Fills happen about a minute after the
  decision.
- **Sample.** One computer, one connection and one period. Replication, by the author and by others,
  is the remedy.
- **Independence.** The developer and the researcher are the same team. Pre-registration, the
  pre-specified controls and public replication are the safeguards.
- **Multiple testing.** The lab also lets users test their own strategies described in words. Those
  tries are logged and are not part of E1 or E2. Only registered experiments count as results.

## 3.10 Accessibility and consent in the instrument

The lab is built as a disability accommodation, and its design is part of the method:
- every control has a VoiceOver label, and the main commands have keyboard shortcuts;
- every result can be read aloud;
- risks are stated in plain language;
- no agent starts until the user ticks a consent box after hearing what the agent will do and how it
  can lose.

A strategy described in words is never run as code. It is translated into a fixed set of checked
rules, and the rules are read back to the user before anything starts. Testing these features with
other disabled users is a separate future study that needs ethics review. This paper reports only the
author's own use.

## 3.11 Ethics

Stages 1 and 2 use only pretend money and the author's own time, so no other participants are
involved. No personal financial data enters the research data: the household budget feature keeps its
data in a separate file that is never exported. The software and the paper give no financial advice.
Past simulated results do not predict real ones.
