# Experiment registry

Each hypothesis is written down **before** live results are read, so results cannot be
reinterpreted afterwards. Never edit an entry after its data collection starts. Add a dated
note instead. Negative and null results are kept.

## E1. Cross-market fair value (registered 2026-12-10, before any live data)

**Question.** Do Kalshi's Bitcoin "above the strike" contracts (series KXBTCD) stray from a
simple volatility-based fair chance by more than trading costs, often enough to produce net
value for a $25 account?

**Method.** The comparison is `compare --strategy fairvalue` on live public prices, recorded by
the background recorder. It runs seven agents with $25 each:
- three fair-value agents: prediction trades, Bitcoin trades, and both markets;
- two random no-skill controls, paying the same costs;
- holding cash, and holding Bitcoin.

The fair chance comes from a driftless lognormal model, with volatility estimated from up to
six hours of recorded Bitcoin mids. Engine `paper-v2`: Kalshi taker fee 0.07 × contracts ×
price × (1 − price), Coinbase 0.6%, modeled slippage, fills at the next observation, and
quotes older than two minutes rejected.

**Rules fixed now.**
- Buy YES when the fair chance exceeds the ask by more than the fee plus 0.02.
- Sell when the bid exceeds the fair chance by the same amount.
- No new purchases in the last 15 minutes before close.

**What would count as support.** All of these must hold:
1. The fair-value prediction agent ends above holding cash after all costs.
2. It ends above the random prediction control.
3. It has completed at least 30 trades.
4. Its result has the same sign in the first and second half of the collection period.

Anything less is recorded as not supported. One collection period is one sample, so support
here would justify a longer, repeated run. It would not justify real money.

**Known weaknesses.**
- The model ignores drift, fat tails and the index Kalshi settles on (CF Benchmarks BRTI, not
  Coinbase).
- The simulated fees are taker fees only.
- Fills assume the displayed depth is available.
- Gaps while the Mac sleeps reduce the number of observations.

**Note added 2026-12-10, before any live data was collected.** This note states how the
criteria are computed, without changing them. They are checked by `lab.py judge`, or Command-J in the app.
- Criterion 1 counts electricity as a cost. Electricity is the measured computer time per recording,
  at 10 watts and the owner's price per kilowatt-hour, plus, if the owner sets it, the power of
  keeping the Mac awake only for the lab. Each agent is charged the full amount.
- Criterion 2 compares the fair-value prediction agent with the random prediction control in the
  same comparison. Both pay the same electricity, so it is left out of that comparison.
- For criterion 4, the halves split the collection period at its midpoint in time. Each half's
  result is the agent's gain over holding cash during that half, with half the electricity charged.
  Both halves must be positive.
- The verdict is "supported" only if all four hold. It is "not supported" once there are 30 or more
  trades and any criterion fails. Otherwise it is "not enough data yet".

**Second note added 2026-12-10, before any live data was collected.** The judge also reports two
things for information only. Neither changes the verdict.
- A precision line: the number of closed trades, the average result per contract, its standard error,
  and the number of trades needed to tell an edge from luck.
- A shadow order check of the agent's trades (`lab.py shadow`): displayed depth, quote freshness,
  and the gap between the price seen and the price paper trading assumed.

`lab.py replay --strategy fairvalue` re-runs this experiment on an exported frames.jsonl, for
replication. The staged plan beyond E1 is in [RESEARCH_PROTOCOL.md](RESEARCH_PROTOCOL.md).

**Status.** Started 2026-12-11 at 07:40 UTC with code at commit 68de84b: seven agents at $25 each on live prices, background recorder every 60 seconds. The protocol's OSF posting has not been done yet; this git history is the timestamped record until then.

## E1 observation gap, documented December 13, 2026

The last stored success before the interruption was observation 1,296 at
2026-12-12 06:14:02 UTC. The login job was unloaded when inspected.
With the director's approval, recording resumed on the same database at
2026-12-14 04:48:20 UTC (December 13 at 10:48 PM Central) with observation
1,297. The interval between observations was 46 hours, 34 minutes and 18 seconds.
The recorder upgrade added a stall warning to status reporting. The public data
sources, 60-second schedule and simulation rules are unchanged.
No observations were filled in. Report this interruption when evaluating
coverage, quote freshness and the two time periods. Do not treat it as
continuous observation or count missing time as evidence of market behavior.

## E0. Momentum on synthetic practice data (2026-12-10)

This is a demonstration only, not evidence. On the 48-frame synthetic series, every momentum
group that traded lost money after costs. Cash held $25.00. This shows the cost model works.
It says nothing about real markets.
