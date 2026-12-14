#!/bin/bash
# Build the signed Accessible Budget Mac app against suite-shared. Prints the app's location when done.
set -eu
repo="$(cd "$(dirname "$0")/.." && pwd)"
shared="$(cd "$repo/../suite-shared" && pwd)"
build_dir="${ACCESSIBLE_FINANCES_BUILD_DIR:-$HOME/Library/Application Support/Accessible Finances/Build}"
app="$build_dir/Accessible Budget.app"
rm -rf "$app"
mkdir -p "$app/Contents/MacOS" "$app/Contents/Resources/finance_lab"
cp "$repo/mac/BudgetInfo.plist" "$app/Contents/Info.plist"
cp "$repo/lab.py" "$app/Contents/Resources/lab.py"
cp "$repo"/finance_lab/*.py "$app/Contents/Resources/finance_lab/"
sources=(
    "$shared/SuiteSpeech.swift"
    "$repo/mac/PanelKit.swift"
    "$repo/mac/HouseholdWindow.swift"
    "$repo/mac/BudgetAppDelegate.swift"
    "$repo/mac/budget_main.swift"
)
if [ "${ACCESSIBLE_FINANCES_SMOKE_TEST:-0}" = "1" ] || [ "${ACCESSIBLE_BUDGET_SMOKE_TEST:-0}" = "1" ]; then
    sources+=(-D BUDGET_SMOKE_TEST "$repo/mac/BudgetSmokeTest.swift")
fi
appearance_object="$(mktemp /tmp/budget-appearance.XXXXXX)"
trap 'rm -f "$appearance_object"' EXIT
xcrun clang -fobjc-arc -c "$shared/ArchiveAppearance.m" -o "$appearance_object"
xcrun swiftc -swift-version 5 -O -parse-as-library -import-objc-header "$shared/ArchiveAppearance.h" "${sources[@]}" "$appearance_object" \
    -o "$app/Contents/MacOS/AccessibleBudget"
"$shared/signing.sh" --sign "$app" local.accessiblebudget.desktop
printf '%s\n' "$app"
