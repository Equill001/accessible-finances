#!/bin/bash
# Build signed Accessible Finances.app and Accessible Budget.app against suite-shared.
# When building normally (without ACCESSIBLE_FINANCES_BUILD_DIR or smoke-test mode), installs both into ~/Applications.
set -eu
repo="$(cd "$(dirname "$0")/.." && pwd)"
shared="$(cd "$repo/../suite-shared" && pwd)"
default_build_dir="$HOME/Library/Application Support/Accessible Finances/Build"
build_dir="${ACCESSIBLE_FINANCES_BUILD_DIR:-$default_build_dir}"
app="$build_dir/Accessible Finances.app"
rm -rf "$app"
mkdir -p "$app/Contents/MacOS" "$app/Contents/Resources/finance_lab"
cp "$repo/mac/Info.plist" "$app/Contents/Info.plist"
cp "$repo/lab.py" "$app/Contents/Resources/lab.py"
cp "$repo"/finance_lab/*.py "$app/Contents/Resources/finance_lab/"
sources=(
    "$shared/SuiteSpeech.swift"
    "$repo/mac/PanelKit.swift"
    "$repo/mac/PlannerWindow.swift"
    "$repo/mac/StrategyWindow.swift"
    "$repo/mac/FinanceWindow.swift"
    "$repo/mac/main.swift"
)
if [ "${ACCESSIBLE_FINANCES_SMOKE_TEST:-0}" = "1" ]; then
    sources+=(-D SMOKE_TEST "$repo/mac/SmokeTest.swift")
fi
appearance_object="$(mktemp /tmp/finances-appearance.XXXXXX)"
trap 'rm -f "$appearance_object"' EXIT
xcrun clang -fobjc-arc -c "$shared/ArchiveAppearance.m" -o "$appearance_object"
xcrun swiftc -swift-version 5 -O -import-objc-header "$shared/ArchiveAppearance.h" "${sources[@]}" "$appearance_object" \
    -o "$app/Contents/MacOS/AccessibleFinances"
"$shared/signing.sh" --sign "$app" org.accessible-finances.lab

budget_app="$("$repo/mac/build_budget.sh")"

install_app() {
    local src="$1"
    local install_dir="$2"
    local dest="$install_dir/$(basename "$src")"
    mkdir -p "$install_dir"
    local stage
    stage="$(mktemp -d "$install_dir/.install.XXXXXX")"
    cp -R "$src" "$stage/$(basename "$src")"
    rm -rf "$dest"
    mv "$stage/$(basename "$src")" "$dest"
    rmdir "$stage"
    codesign --verify --strict "$dest"
    printf '%s\n' "$dest"
}

if [ "${ACCESSIBLE_FINANCES_SMOKE_TEST:-0}" != "1" ] && [ "${ACCESSIBLE_FINANCES_SKIP_INSTALL:-0}" != "1" ] && [ "$build_dir" = "$default_build_dir" ]; then
    install_dir="${ACCESSIBLE_FINANCES_INSTALL_DIR:-$HOME/Applications}"
    installed_finance="$(install_app "$app" "$install_dir")"
    installed_budget="$(install_app "$budget_app" "$install_dir")"
    printf '%s\n' "$installed_finance" "$installed_budget"
    registrar="$shared/register_current_app.py"
    if [ "$install_dir" = "$HOME/Applications" ] && [ -f "$registrar" ]; then
        /usr/bin/python3 "$registrar" register finance "$installed_finance" --repo "$repo" >/dev/null
        /usr/bin/python3 "$registrar" register budget "$installed_budget" --repo "$repo" >/dev/null
    fi
else
    printf '%s\n' "$app"
    printf '%s\n' "$budget_app"
fi
