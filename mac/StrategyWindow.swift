import AppKit

/// "Describe a Strategy": type or dictate a strategy in your own words. The lab reads it back as
/// exact rules, tests it beside a coin-flip control and holding cash, and starts it as a live
/// paper experiment only after a consent checkbox. Words never become code; see finance_lab/custom.py.
final class StrategyWindow: NSObject, NSWindowDelegate, NSTextFieldDelegate {
    let window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 900, height: 760),
                          styleMask: [.titled, .closable, .resizable, .miniaturizable],
                          backing: .buffered, defer: false)
    let words = PanelKit.field("", label: "Your strategy in your own words")
    let name = PanelKit.field("", label: "A short name for this strategy")
    let risk = NSPopUpButton(frame: .zero, pullsDown: false)
    let results = ReadingTextView()
    let feedback = NSTextField(wrappingLabelWithString: "")
    lazy var readButton = PanelKit.button("Read It Back", self, #selector(readBack))
    lazy var testButton = PanelKit.button("Test It", self, #selector(testIt))
    lazy var startButton = PanelKit.button("Start Live Paper Experiment…", self, #selector(startIt))
    lazy var speakButton = PanelKit.button("Speak Result", self, #selector(speakResult))

    private unowned let owner: FinanceWindow
    private(set) var busy = false
    private(set) var ready = false
    private(set) var lastText = ""
    private var readWords = ""

    init(owner: FinanceWindow) {
        self.owner = owner
        super.init()
        build()
    }

    private func build() {
        window.title = "Describe a Strategy"
        window.minSize = NSSize(width: 600, height: 520)
        window.isReleasedWhenClosed = false
        window.delegate = self
        window.tabbingMode = .disallowed
        feedback.setAccessibilityLabel("Strategy status")
        let note = NSTextField(wrappingLabelWithString:
            "Pretend money only. Describe when to buy and when to sell, with numbers, then press Return to hear "
            + "how the lab reads it. For example: buy a Kalshi contract when the price is below 30 cents, and "
            + "sell at a 10 cent profit or a 15 cent loss.")
        words.target = self
        words.delegate = self
        words.action = #selector(readBack)
        words.placeholderString = "Buy a Kalshi contract when…"
        name.placeholderString = "For example: cheap contracts"
        risk.addItems(withTitles: ["Careful", "Balanced", "Adventurous"])
        risk.setAccessibilityLabel("Risk level")
        let scroll = PanelKit.readingArea(results, label: "How the lab reads your strategy, and test results")
        PanelKit.setText("Nothing read yet.", in: results)
        _ = PanelKit.install([note, NSTextField(labelWithString: "Your strategy:"), words,
                              PanelKit.row([NSTextField(labelWithString: "Name:"), name,
                                            NSTextField(labelWithString: "Risk:"), risk]),
                              PanelKit.row([readButton, testButton, startButton, speakButton]), feedback,
                              PanelKit.heading("How the Lab Reads It"), scroll],
                             fullWidth: [note, words, feedback, scroll], in: window)
        let order: [NSView] = [words, name, risk, readButton, testButton, startButton, speakButton, results]
        for (index, view) in order.enumerated() { view.nextKeyView = order[(index + 1) % order.count] }
        window.initialFirstResponder = words
        ArchiveAppearance.prepare(window)
        updateControls()
    }

    func show() {
        if !window.isVisible { window.center() }
        window.makeKeyAndOrderFront(nil)
        window.makeFirstResponder(words)
    }

    private var text: String { words.stringValue.trimmingCharacters(in: .whitespacesAndNewlines) }
    private var riskKey: String { (risk.titleOfSelectedItem ?? "Careful").lowercased() }

    private func updateControls() {
        let hasWords = !text.isEmpty
        readButton.isEnabled = !busy && hasWords
        testButton.isEnabled = !busy && hasWords
        startButton.isEnabled = !busy && ready && readWords == text
        speakButton.isEnabled = !lastText.isEmpty
    }

    private func show(_ text: String, announce: String? = nil) {
        lastText = text
        PanelKit.setText(text, in: results)
        PanelKit.announce(announce ?? text, in: window)
    }

    private func run(_ action: String, extra: [String] = [], done: @escaping ([String: Any]) -> Void) {
        guard !busy, !text.isEmpty else { return }
        busy = true
        updateControls()
        var args = ["strategy", action, "--text", text, "--risk", riskKey] + extra
        if ProcessInfo.processInfo.environment["ACCESSIBLE_FINANCES_PLANNER_AI"] == "off" { args += ["--ai", "off"] }
        owner.lab.run(args) { result in
            self.busy = false
            switch result {
            case .success(let data): done(data)
            case .failure(let error):
                self.feedback.stringValue = error.localizedDescription
                PanelKit.announce(error.localizedDescription, in: self.window)
            }
            self.updateControls()
        }
    }

    @objc func readBack() {
        // Leaving the box also sends this action; an empty box is not a request to read.
        guard !busy, !text.isEmpty else { updateControls(); return }
        feedback.stringValue = "Reading…"
        let asked = text
        run("read") { data in
            self.ready = data["ready"] as? Bool == true
            self.readWords = self.ready ? asked : ""
            self.feedback.stringValue = self.ready
                ? "Check the reading. If it is right, choose Test It, or Start Live Paper Experiment."
                : "The lab needs more detail. Change your words and press Return again."
            self.show(data["text"] as? String ?? "")
        }
    }

    @objc func testIt() {
        guard !busy, !text.isEmpty else { return }
        feedback.stringValue = "Testing. This can take a minute…"
        PanelKit.announce("Testing.", in: window)
        let asked = text
        run("test") { data in
            if let spec = data["spec"] as? [String: Any], !spec.isEmpty {
                self.ready = true
                self.readWords = asked
            }
            self.feedback.stringValue = "Test finished."
            let full = data["text"] as? String ?? ""
            // Announce the results first; the reading is in the text area above them.
            let parts = full.components(separatedBy: "\n\n")
            self.show(full, announce: parts.count > 1 ? parts[1] : full)
        }
    }

    /// The reading is shown in full; Start stays disabled until the box is checked.
    @objc func startIt() {
        guard ready, readWords == text, window.attachedSheet == nil else { return }
        let understood = PanelKit.checkbox("I understand this is pretend money, what these rules will do, and how they can lose.")
        let alert = NSAlert()
        alert.messageText = "Start this strategy as a live paper experiment?"
        alert.informativeText = lastText.components(separatedBy: "\n\n").first ?? lastText
        alert.accessoryView = PanelKit.form([("", understood)])
        let start = alert.addButton(withTitle: "Start Experiment")
        alert.addButton(withTitle: "Not Yet")
        start.isEnabled = false
        understood.target = self
        understood.action = #selector(consentToggled(_:))
        consentButton = start
        ArchiveAppearance.styleSheet(alert.window)
        alert.window.initialFirstResponder = understood
        alert.beginSheetModal(for: window) { response in
            self.consentButton = nil
            guard response == .alertFirstButtonReturn, understood.state == .on else { return }
            let label = self.name.stringValue.trimmingCharacters(in: .whitespacesAndNewlines)
            self.run("start", extra: ["--name", label, "--consent", "I understand"]) { data in
                self.ready = false
                self.feedback.stringValue = "Started. It runs whenever live prices are recorded."
                self.show(data["text"] as? String ?? "Started.")
                self.owner.plannerStartedAgent(source: "live")
            }
        }
    }

    private weak var consentButton: NSButton?

    @objc func consentToggled(_ sender: NSButton) {
        consentButton?.isEnabled = sender.state == .on
    }

    @objc func speakResult() { owner.speech.speak(lastText) }

    func controlTextDidChange(_ obj: Notification) { updateControls() }
}
