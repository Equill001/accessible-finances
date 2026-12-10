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

**Status.** Registered. Not started.

Note, 2026-12-10, before data collection: `lab.py evaluate` (and `evaluation.txt` in every export)
applies the four criteria above exactly as written. It also reports a random-entry null, cost
doubling and data gaps as context. These extra numbers do not change the support rule.

## E0. Momentum on synthetic practice data (2026-12-10)

This is a demonstration only, not evidence. On the 48-frame synthetic series, every momentum
group that traded lost money after costs. Cash held $25.00. This shows the cost model works.
It says nothing about real markets.
