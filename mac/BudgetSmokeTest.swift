import AppKit

/// Drives the standalone Accessible Budget window with a disposable household database.
func runBudgetSmokeTest(_ controller: BudgetAppDelegate) {
    func fail(_ message: String) -> Never {
        fputs("Budget smoke test failed: \(message)\n", stderr)
        exit(1)
    }

    func waitFor(_ label: String, _ condition: @escaping () -> Bool, then next: @escaping () -> Void) {
        let deadline = Date().addingTimeInterval(30)
        Timer.scheduledTimer(withTimeInterval: 0.1, repeats: true) { timer in
            if condition() {
                timer.invalidate()
                next()
            } else if Date() >= deadline {
                fail(label)
            }
        }
    }

    func descendants(_ view: NSView) -> [NSView] { [view] + view.subviews.flatMap(descendants) }

    let home = controller.household
    guard let content = home.window.contentView else { fail("Household window missing.") }
    guard Bundle.main.bundleIdentifier == "local.accessiblebudget.desktop" else {
        fail("Unexpected bundle identifier: \(Bundle.main.bundleIdentifier ?? "nil")")
    }

    let buttons = descendants(content).compactMap { $0 as? NSButton }
    guard buttons.count >= 5 else { fail("Expected five action buttons, found \(buttons.count).") }
    for button in buttons where (button.accessibilityLabel() ?? "").isEmpty {
        fail("A button has no accessibility label: \(button.title)")
    }
    for control: NSView in [home.monthMenu, home.summary, home.benefits, home.feedback] {
        if (control.accessibilityLabel() ?? "").isEmpty {
            fail("A household control has no accessibility label.")
        }
    }

    // Verify complete nextKeyView loop starting from importButton (allowing internal AppKit wrapper views).
    var visited: [ObjectIdentifier] = []
    var cursor: NSView? = home.importButton
    while let current = cursor, visited.count < 200 {
        let oid = ObjectIdentifier(current)
        if visited.contains(oid) { break }
        visited.append(oid)
        cursor = current.nextKeyView
    }
    let required: [NSView] = [home.importButton, home.benefitsButton, home.budgetButton,
                              home.ruleButton, home.speakButton, home.monthMenu,
                              home.summary, home.benefits]
    guard required.allSatisfy({ $0.nextKeyView != nil && visited.contains(ObjectIdentifier($0)) }),
          cursor === home.importButton else {
        fail("Keyboard nextKeyView loop is incomplete (visited=\(visited.count), cursor=\(String(describing: cursor))).")
    }

    // Verify menus and ensure zero trading/crypto/Kalshi items exist.
    guard let menuBar = NSApp.mainMenu else { fail("Main menu missing.") }
    guard menuBar.item(withTitle: "Lab") == nil, menuBar.item(withTitle: "Experiment") == nil else {
        fail("Trading lab menus must not appear in Accessible Budget.")
    }
    guard let householdMenu = menuBar.item(withTitle: "Household")?.submenu else { fail("Household menu missing.") }
    for title in ["Import Bank Statement…", "Benefits Settings…", "Set a Budget…", "Fix a Category…", "Refresh"] {
        guard let item = householdMenu.item(withTitle: title), !item.keyEquivalent.isEmpty else {
            fail("Household menu command without shortcut: \(title)")
        }
    }
    guard householdMenu.item(withTitle: "Check Accessibility Core") != nil else {
        fail("Check Accessibility Core menu item missing.")
    }
    guard menuBar.item(withTitle: "Speech")?.submenu?.item(withTitle: "Speak Summary") != nil else {
        fail("Speech menu missing.")
    }

    // Check UI text has zero trading/crypto/Kalshi jargon.
    let uiTexts = ([home.window.title]
        + descendants(content).compactMap { ($0 as? NSTextField)?.stringValue }
        + buttons.map(\.title)
        + menuBar.items.flatMap { [$0.title] + ($0.submenu?.items.map(\.title) ?? []) })
        .joined(separator: " ")
        .lowercased()
    for banned in ["kalshi", "bitcoin", "coinbase", "simulated agent", "paper experiment", "planner"] {
        if uiTexts.contains(banned) {
            fail("Found unexpected jargon '\(banned)' in Accessible Budget UI.")
        }
    }

    waitFor("Household summary and benefits never loaded.", {
        !home.busy && home.loaded
            && home.summary.string.contains("No bank statements")
            && home.benefits.string.contains("Benefits check")
    }) {
        // Verify disposable household profile round-trip via LabBridge (--app-id accessible-budget).
        controller.lab.run(["household", "profile", "--set", "ssi=yes", "--set", "countable_resources=1500"]) { res in
            guard case .success = res else { fail("Failed updating disposable household profile.") }
            home.reload()
            waitFor("Updated benefits text never reflected SSI setting.", {
                !home.busy && home.benefits.string.contains("$2,000.00") && home.benefits.string.contains("$500.00 of room")
            }) {
                print("Budget smoke test passed: standalone window, labels, nextKeyView loop, menus, zero trading jargon, summary and benefits check.")
                exit(0)
            }
        }
    }
}
