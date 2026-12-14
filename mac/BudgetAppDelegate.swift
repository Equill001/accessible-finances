import AppKit

final class BudgetAppDelegate: NSObject, NSApplicationDelegate, NSMenuItemValidation {
    let lab: LabBridge
    let speech = SuiteSpeech(appName: "Accessible Budget")
    lazy var household = HouseholdWindow(lab: lab, speech: speech)
    private var sizeTimer: Timer?

    static let householdFolder = FileManager.default.homeDirectoryForCurrentUser
        .appendingPathComponent("Library/Application Support/Accessible Finances/Household")

    override init() {
        let environment = ProcessInfo.processInfo.environment
        let fallback = Self.householdFolder.appendingPathComponent("budget-ui.sqlite3").path
        lab = LabBridge(database: environment["ACCESSIBLE_FINANCES_DATABASE"] ?? fallback,
                        appId: "accessible-budget")
        super.init()
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        buildMenus()
        household.show()
        NSApp.activate(ignoringOtherApps: true)
        sizeTimer = Timer.scheduledTimer(withTimeInterval: 3, repeats: true) { _ in
            ArchiveAppearance.refreshSharedSize()
        }
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }

    func applicationWillTerminate(_ notification: Notification) {
        sizeTimer?.invalidate()
    }

    private func buildMenus() {
        let bar = NSMenu()
        func menu(_ title: String, _ items: [(String, Selector?, String, NSEvent.ModifierFlags)]) {
            let item = NSMenuItem()
            item.title = title
            let submenu = NSMenu(title: title)
            for (name, action, key, modifiers) in items {
                if name == "-" {
                    submenu.addItem(.separator())
                    continue
                }
                let entry = submenu.addItem(withTitle: name, action: action, keyEquivalent: key)
                entry.keyEquivalentModifierMask = modifiers
                if let action {
                    if responds(to: action) {
                        entry.target = self
                    } else if household.responds(to: action) {
                        entry.target = household
                    }
                }
            }
            item.submenu = submenu
            bar.addItem(item)
        }
        let cmd: NSEvent.ModifierFlags = [.command]
        let shiftCmd: NSEvent.ModifierFlags = [.command, .shift]
        menu("Accessible Budget", [
            ("About Accessible Budget", #selector(about), "", cmd),
            ("-", nil, "", cmd),
            ("Quit Accessible Budget", #selector(NSApplication.terminate(_:)), "q", cmd),
        ])
        menu("Edit", [
            ("Copy", #selector(NSText.copy(_:)), "c", cmd),
            ("Select All", #selector(NSText.selectAll(_:)), "a", cmd),
        ])
        menu("Household", [
            ("Import Bank Statement…", #selector(HouseholdWindow.importStatement), "i", cmd),
            ("Benefits Settings…", #selector(HouseholdWindow.benefitsSettings), "b", cmd),
            ("Set a Budget…", #selector(HouseholdWindow.setBudget), "b", shiftCmd),
            ("Fix a Category…", #selector(HouseholdWindow.fixCategory), "r", shiftCmd),
            ("-", nil, "", cmd),
            ("Refresh", #selector(refreshNow), "r", cmd),
            ("Check Accessibility Core", #selector(checkCore), "", cmd),
        ])
        menu("View", [
            ("Larger Interface Size", #selector(largerText), "=", cmd),
            ("Smaller Interface Size", #selector(smallerText), "-", cmd),
            ("Default Interface Size", #selector(defaultText), "0", cmd),
            ("Interface Size…", #selector(showInterfaceSize), "", cmd),
        ])
        menu("Speech", [
            ("Speak Summary", #selector(HouseholdWindow.speakSummary), "s", shiftCmd),
            ("Stop Speech", #selector(stopSpeech), "u", shiftCmd),
            ("-", nil, "", cmd),
            ("Enable Personal Voice…", #selector(enablePersonalVoice), "", cmd),
            ("Choose Reading Voice…", #selector(chooseReadingVoice), "", cmd),
        ])
        NSApp.mainMenu = bar
    }

    @objc func refreshNow() {
        household.reload(month: household.monthMenu.titleOfSelectedItem)
        household.announce("Refreshed.")
    }

    @objc func checkCore() {
        lab.run(["core"]) { result in
            switch result {
            case .success(let reply):
                var parts: [String] = []
                if let message = reply["message"] as? String, !message.isEmpty {
                    parts.append(message)
                }
                if let activity = reply["activity"] as? [String: Any],
                   let activityMessage = activity["message"] as? String, !activityMessage.isEmpty {
                    parts.append(activityMessage)
                }
                self.household.announce(parts.joined(separator: " "))
            case .failure(let error):
                self.household.announce("Accessibility Core check failed. \(error.localizedDescription)")
            }
        }
    }

    @objc func largerText() { ArchiveAppearance.setPoints(ArchiveAppearance.points() + 2) }
    @objc func smallerText() { ArchiveAppearance.setPoints(ArchiveAppearance.points() - 2) }
    @objc func defaultText() { ArchiveAppearance.setPoints(24) }

    @objc func showInterfaceSize() {
        guard household.window.attachedSheet == nil else { return }
        let alert = NSAlert()
        alert.messageText = "Interface Size"
        alert.informativeText = "Set the text size shared by Accessible Budget, Accessibility Core and Accessible Archive."
        alert.accessoryView = ArchiveAppearance.sizeControl()
        alert.addButton(withTitle: "Done")
        ArchiveAppearance.styleSheet(alert.window)
        alert.beginSheetModal(for: household.window)
    }

    @objc func stopSpeech() { speech.stop() }
    @objc func enablePersonalVoice() { speech.authorize { [weak self] status in self?.household.announce(status) } }
    @objc func chooseReadingVoice() {
        guard household.window.attachedSheet == nil else { return }
        speech.chooseVoice(for: household.window)
    }

    @objc func about() {
        let alert = NSAlert()
        alert.messageText = "Accessible Budget"
        alert.informativeText = "A local, private household budget and benefits check tool. Import CSV bank "
            + "statements you download, track monthly spending against budgets, and check SSI, SSDI and ABLE limits. "
            + "Everything stays on this Mac."
        alert.addButton(withTitle: "Close")
        ArchiveAppearance.styleSheet(alert.window)
        alert.beginSheetModal(for: household.window)
    }

    func validateMenuItem(_ menuItem: NSMenuItem) -> Bool {
        if menuItem.action == #selector(stopSpeech) {
            return speech.isSpeaking
        }
        return true
    }
}
