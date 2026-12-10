# Accessible Finances: instructions for any coding assistant

Read [DEVELOPMENT_HANDOFF.md](DEVELOPMENT_HANDOFF.md) first, and the [charter](MASTER_PROJECT_CHARTER.md) before changing scope.
The same rules are in [CLAUDE.md](CLAUDE.md) for Claude Code. Keep the two in step.

- Purpose: a disability accommodation for financial independence. Users may be blind or low-vision and use VoiceOver, magnification and text-to-speech. Write plain, screen-reader-friendly text. Avoid tables when prose works. Never require routine Terminal use for end users.
- **Simulation only.** No order endpoints, account credentials, wallet keys or real-money paths. Market adapters are read-only and public.
- Deterministic code owns accounting, risk and authorization. AI or strategy output is untrusted input to it.
- Fail closed: missing, stale or invalid data must never produce a simulated trade. Preserve records. Never overwrite exports.
- Report net of fees, spread, slippage and operating cost, in dollars and percent. Synthetic results are never evidence. Keep negative findings.
- Standalone first: Accessibility Core is optional and discovered, never required. Do not edit Core or Archive repositories without separate permission.
- Python standard library only, compatible with `/usr/bin/python3` 3.9. Ask before adding dependencies.
- Before calling work verified, run `/usr/bin/python3 -m unittest discover -s tests -v`.
- Third-party code in `third_party/research/` is reference only (git-ignored). The project is GPL-3.0, so Cody Hurst's GPL-3.0 code may be reused. Record any reuse, with attribution, in THIRD_PARTY_RESEARCH.md.
- At each milestone, update DEVELOPMENT_HANDOFF.md: what changed, what was tested, what remains, decisions, input needed, and resume commands.
