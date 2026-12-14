#!/bin/bash
# Build disposable test copies of Accessible Finances and Accessible Budget and drive both real windows.
set -eu
repo="$(cd "$(dirname "$0")/.." && pwd)"
sandbox="$(mktemp -d /tmp/finances-smoke.XXXXXX)"
trap 'rm -rf "$sandbox"' EXIT

ACCESSIBLE_FINANCES_BUILD_DIR="$sandbox" ACCESSIBLE_FINANCES_SMOKE_TEST=1 "$repo/mac/build.sh" >/dev/null

ACCESSIBLE_FINANCES_SMOKE_TEST=1 ACCESSIBLE_FINANCES_DATABASE="$sandbox/smoke.sqlite3" \
    ACCESSIBLE_FINANCES_RECORDER_STATE="$sandbox/recorder" ACCESSIBLE_FINANCES_HOUSEHOLD="$sandbox/household.sqlite3" \
    ACCESSIBLE_FINANCES_CORE_STATE="$sandbox/core" ACCESSIBLE_FINANCES_PLANNER_AI=off ACCESSIBLE_FINANCES_COSTS="$sandbox/costs.json" \
    "$sandbox/Accessible Finances.app/Contents/MacOS/AccessibleFinances"

ACCESSIBLE_BUDGET_SMOKE_TEST=1 ACCESSIBLE_FINANCES_DATABASE="$sandbox/budget.sqlite3" \
    ACCESSIBLE_FINANCES_RECORDER_STATE="$sandbox/recorder" ACCESSIBLE_FINANCES_HOUSEHOLD="$sandbox/budget-household.sqlite3" \
    ACCESSIBLE_FINANCES_CORE_STATE="$sandbox/core" ACCESSIBLE_FINANCES_COSTS="$sandbox/costs.json" \
    "$sandbox/Accessible Budget.app/Contents/MacOS/AccessibleBudget"
