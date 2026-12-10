# Third-party research and attribution

## Accessible Trade Terminal, by Cody Hurst

- Source: https://github.com/churst90/accessible-trade-terminal. A local clone is in
  `third_party/research/accessible-trade-terminal` (git-ignored, full history, last commit
  `c198adc6`, 2026-12-06, 1,490 commits).
- License: **GNU GPL-3.0**. No code has been copied into Accessible Finances.
- What it is: a C#/.NET 10 trading terminal built by a blind trader for blind and visually
  impaired traders. It covers sonified charts, designed speech, 35 data sources including Kalshi
  and Coinbase, and paper and live trading. Its WebHost build runs in a browser on macOS. .NET is
  not installed on this Mac.
- What matters most for this project: his **Strategy Lab** and **Alpha Ledger**
  (`docs/ALPHA_LEDGER.md`), a pre-registered research programme with random-entry nulls,
  block-permutation family-wise tests, split-half sign checks and noise injection. His stated
  prior: a successful quantitative strategy's out-of-sample R² is about 0.03–0.04, and nothing in
  his ledger beats it. Most tested claims are recorded as nulls. Survivors include
  cross-sectional momentum in equities and time-series trend following in crypto (mainly as
  drawdown control).
- Ideas to adapt here, with attribution: money events on a speech channel that never goes quiet;
  a spoken order review before any action; pre-registration and a machine-readable ledger of
  findings; random-entry and exposure-matched null controls.

## Code reused from this ecosystem

- `mac/ArchiveAppearance.h` and `.m` are copied from Accessibility Core (MIT), which adapted them
  from Accessible Archive. `mac/FinanceSpeech.swift` is adapted from Core's `CoreSpeech.swift`.

## Public data feeds used (read-only, unauthenticated)

- Coinbase Exchange public level-1 order book, `BTC-USD`.
- Kalshi Trade API v2 public market list, series `KXBTCD` (settles on the CF Benchmarks BRTI).

Check each provider's terms before any redistribution of recorded data.
