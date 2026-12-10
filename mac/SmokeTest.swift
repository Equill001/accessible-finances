import AppKit

/// Drives the real window with a disposable experiment file. Build with `mac/test.sh`.
func runSmokeTest(_ controller: FinanceWindow) {
    func fail(_ message: String) -> Never {
        fputs("Smoke test failed: \(message)\n", stderr)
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

    guard let content = controller.window.contentView else { fail("Window missing.") }
    let buttons = descendants(content).compactMap { $0 as? NSButton }
    guard buttons.count >= 8 else { fail("Expected eight action buttons, found \(buttons.count).") }
    for button in buttons where (button.accessibilityLabel() ?? "").isEmpty {
        fail("A button has no accessibility label: \(button.title)")
    }
    for area in [controller.market, controller.agents, controller.records] where (area.accessibilityLabel() ?? "").isEmpty {
        fail("A reading area has no accessibility label.")
    }
    guard let lab = NSApp.mainMenu?.item(withTitle: "Lab")?.submenu else { fail("Lab menu missing.") }
    for title in ["Record Next Observation", "Run Practice Series", "Pause All Agents", "New Agent…", "Agent Controls…"] {
        guard let item = lab.item(withTitle: title), !item.keyEquivalent.isEmpty else {
            fail("Lab command without a shortcut: \(title)")
        }
    }
    guard lab.item(withTitle: "Pause All Agents")?.keyEquivalent == "." else { fail("Pause All must be Command-period.") }
    guard NSApp.mainMenu?.item(withTitle: "Experiment")?.submenu?.item(withTitle: "Background Recorder…")?
            .keyEquivalent == "b" else { fail("Background Recorder command missing.") }
    guard NSApp.mainMenu?.item(withTitle: "Speech")?.submenu?.item(withTitle: "Speak Focused Area") != nil else {
        fail("Speech menu missing.")
    }
    guard lab.item(withTitle: "Talk with the Planner…")?.keyEquivalent == "t",
          NSApp.mainMenu?.item(withTitle: "Household")?.submenu?.item(withTitle: "Household Budget and Benefits…") != nil,
          NSApp.mainMenu?.item(withTitle: "Speech")?.submenu?.item(withTitle: "Speak Briefing") != nil,
          NSApp.mainMenu?.item(withTitle: "Experiment")?.submenu?.item(withTitle: "Connect to Accessibility Core…") != nil,
          NSApp.mainMenu?.item(withTitle: "Experiment")?.submenu?.item(withTitle: "Judge the Experiment")?.keyEquivalent == "j",
          NSApp.mainMenu?.item(withTitle: "Experiment")?.submenu?.item(withTitle: "Running Costs…") != nil,
          NSApp.mainMenu?.item(withTitle: "Experiment")?.submenu?.item(withTitle: "Shadow Order Check") != nil,
          lab.item(withTitle: "Describe a Strategy…")?.keyEquivalent == "d"
    else { fail("Planner, Household, Briefing or Core menu item missing.") }

    /// Planner and Household windows: labelled controls, a real conversation step, a summary.
    func checkWindows(then next: @escaping () -> Void) {
        controller.openPlanner()
        let planner = controller.planner
        waitFor("Planner never greeted.", { planner.sessionID != nil && !planner.busy }) {
            guard planner.lastReply.contains("Which markets") else { fail("Planner opening question missing.") }
            for view in descendants(planner.window.contentView!) {
                if let button = view as? NSButton, (button.accessibilityLabel() ?? "").isEmpty {
                    fail("Planner button without a label: \(button.title)")
                }
            }
            planner.input.stringValue = "both markets"
            planner.send()
            waitFor("Planner did not answer.", { !planner.busy && planner.lastReply.contains("risk") }) {
                guard planner.conversation.string.contains("You: both markets") else { fail("Conversation not shown.") }
                planner.window.close()
                controller.openHousehold()
                let home = controller.household
                waitFor("Household summary never loaded.", {
                    home.summary.string.contains("No bank statements") && home.benefits.string.contains("Benefits check")
                }) {
                    home.window.close()
                    controller.openStrategy()
                    let strategy = controller.strategy
                    for view in descendants(strategy.window.contentView!) {
                        if let button = view as? NSButton, (button.accessibilityLabel() ?? "").isEmpty {
                            fail("Strategy button without a label: \(button.title)")
                        }
                    }
                    guard !strategy.startButton.isEnabled else { fail("Start enabled before a reading.") }
                    strategy.words.stringValue = "Buy a Kalshi contract when the price is below 30 cents. Sell at a 10 cent profit."
                    strategy.readBack()
                    waitFor("Strategy was never read back.", {
                        !strategy.busy && strategy.lastText.contains("its price is below 30 cents")
                    }) {
                        guard strategy.startButton.isEnabled else { fail("Start not enabled after a reading.") }
                        strategy.testIt()
                        waitFor("Strategy test never finished.", {
                            !strategy.busy && strategy.lastText.contains("coin-flip control")
                        }) {
                            strategy.window.close()
                            next()
                        }
                    }
                }
            }
        }
    }

    waitFor("Initial status never loaded.", { !controller.busy && controller.agents.string != "Loading…" }) {
      checkWindows {
        controller.beginComparison(capital: "25")
        waitFor("Comparison agents never appeared.", { !controller.busy && controller.lastAgents.count == 7 }) {
            controller.runPracticeSeries()
            waitFor("Practice series did not finish.", {
                !controller.busy && controller.feedback.stringValue.contains("practice observations")
                    && controller.agents.string.contains("Observation window")
            }) {
                controller.pauseAll()
                waitFor("Pause All did not pause every agent.", {
                    !controller.busy && controller.lastAgents.count == 7
                        && controller.lastAgents.allSatisfy { ($0["status"] as? String) == "paused" }
                }) {
                  waitFor("Records area does not show the pause.", {
                      controller.records.string.contains("Paused by pause-all")
                  }) {
                    guard controller.statusLine.stringValue.contains("Background recorder") else {
                        fail("Status line does not report the background recorder.")
                    }
                    print("Smoke test passed: window, labels, shortcuts, planner, household, strategy window, comparison, practice series, Pause All and recorder status.")
                    exit(0)
                  }
                }
            }
        }
      }
    }
}
