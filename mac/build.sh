#!/bin/bash
# Build the signed local Mac app. Prints the app's location when done.
set -eu
repo="$(cd "$(dirname "$0")/.." && pwd)"
build_dir="${ACCESSIBLE_FINANCES_BUILD_DIR:-$HOME/Library/Application Support/Accessible Finances/Build}"
app="$build_dir/Accessible Finances.app"
rm -rf "$app"
mkdir -p "$app/Contents/MacOS" "$app/Contents/Resources/finance_lab"
cp "$repo/mac/Info.plist" "$app/Contents/Info.plist"
cp "$repo/lab.py" "$app/Contents/Resources/lab.py"
cp "$repo"/finance_lab/*.py "$app/Contents/Resources/finance_lab/"
sources=("$repo/mac/FinanceSpeech.swift" "$repo/mac/PanelKit.swift" "$repo/mac/PlannerWindow.swift" "$repo/mac/StrategyWindow.swift"
         "$repo/mac/HouseholdWindow.swift" "$repo/mac/FinanceWindow.swift" "$repo/mac/main.swift")
if [ "${ACCESSIBLE_FINANCES_SMOKE_TEST:-0}" = "1" ]; then
    sources+=(-D SMOKE_TEST "$repo/mac/SmokeTest.swift")
fi
appearance_object="$(mktemp /tmp/finances-appearance.XXXXXX)"
trap 'rm -f "$appearance_object"' EXIT
xcrun clang -fobjc-arc -c "$repo/mac/ArchiveAppearance.m" -o "$appearance_object"
xcrun swiftc -swift-version 5 -O -import-objc-header "$repo/mac/ArchiveAppearance.h" "${sources[@]}" "$appearance_object" \
    -o "$app/Contents/MacOS/AccessibleFinances"
codesign --force --sign - "$app"
printf '%s\n' "$app"
