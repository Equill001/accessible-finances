import AppKit

/// "Talk with the Planner": a conversation that sets up one simulated agent with informed consent.
/// The Python planner runs the conversation; this window only shows it and sends what you type
/// (or dictate). Each reply is announced to VoiceOver and the answer field keeps focus.
final class PlannerWindow: NSObject, NSWindowDelegate {
    let window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 900, height: 760),
                          styleMask: [.titled, .closable, .resizable, .miniaturizable],
                          backing: .buffered, defer: false)
    let conversation = ReadingTextView()
    let input = PanelKit.field("", label: "Your answer or question")
    let feedback = NSTextField(wrappingLabelWithString: "")
    lazy var sendButton = PanelKit.button("Send", self, #selector(send))
    lazy var startButton = PanelKit.button("Start Agent…", self, #selector(startAgent))
    lazy var speakButton = PanelKit.button("Speak Last Reply", self, #selector(speakLast))
    lazy var restartButton = PanelKit.button("New Conversation", self, #selector(newConversation))

    private unowned let owner: FinanceWindow
    private(set) var sessionID: Int?
    private(set) var ready = false
    private(set) var busy = false
    private(set) var lastReply = ""
    private var lines: [String] = []

    init(owner: FinanceWindow) {
        self.owner = owner
        super.init()
        build()
    }

    private func build() {
        window.title = "Talk with the Planner"
        window.minSize = NSSize(width: 600, height: 520)
        window.isReleasedWhenClosed = false
        window.delegate = self
        window.tabbingMode = .disallowed
        feedback.setAccessibilityLabel("Planner status")
        let note = NSTextField(wrappingLabelWithString:
            "Pretend money only. Type or dictate your answer, then press Return. Say explain at any time, "
            + "go back to change your last answer, or start over.")
        let scroll = PanelKit.readingArea(conversation, label: "Conversation")
        input.target = self
        input.action = #selector(send)
        input.placeholderString = "For example: both markets"
        _ = PanelKit.install([note, PanelKit.heading("Conversation"), scroll,
                              NSTextField(labelWithString: "Your answer or question:"), input,
                              PanelKit.row([sendButton, startButton, speakButton, restartButton]), feedback],
                             fullWidth: [note, scroll, input, feedback], in: window)
        let order: [NSView] = [input, sendButton, startButton, speakButton, restartButton, conversation]
        for (index, view) in order.enumerated() { view.nextKeyView = order[(index + 1) % order.count] }
        window.initialFirstResponder = input
        ArchiveAppearance.prepare(window)
        updateControls()
    }

    func show() {
        if !window.isVisible { window.center() }
        window.makeKeyAndOrderFront(nil)
        window.makeFirstResponder(input)
        if sessionID == nil { newConversation() }
    }

    private func updateControls() {
        sendButton.isEnabled = !busy && sessionID != nil
        startButton.isEnabled = !busy && ready
        restartButton.isEnabled = !busy
        speakButton.isEnabled = !lastReply.isEmpty
    }

    private func append(_ who: String, _ text: String) {
        lines.append("\(who): \(text)")
        PanelKit.setText(lines.joined(separator: "\n\n"), in: conversation, scrollToEnd: true)
    }

    private func reply(_ text: String) {
        lastReply = text
        append("Planner", text)
        feedback.stringValue = ready ? "The plan is ready. Review it, then choose Start Agent." : ""
        PanelKit.announce(text, in: window)
        window.makeFirstResponder(input)
    }

    private func run(_ args: [String], done: @escaping ([String: Any]) -> Void) {
        busy = true
        updateControls()
        owner.lab.run(["planner"] + args) { result in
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

    @objc func newConversation() {
        guard !busy else { return }
        lines = []
        ready = false
        sessionID = nil
        PanelKit.setText("Starting…", in: conversation)
        var args = ["start"]
        if ProcessInfo.processInfo.environment["ACCESSIBLE_FINANCES_PLANNER_AI"] == "off" { args += ["--ai", "off"] }
        run(args) { data in
            self.sessionID = data["id"] as? Int
            self.reply(data["reply"] as? String ?? "")
        }
    }

    @objc func send() {
        let text = input.stringValue.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !busy, let id = sessionID, !text.isEmpty else { return }
        input.stringValue = ""
        append("You", text)
        feedback.stringValue = "Thinking…"
        say(text, id: id)
    }

    func say(_ text: String, id: Int) {
        var args = ["say", "--id", String(id), "--text", text]
        if ProcessInfo.processInfo.environment["ACCESSIBLE_FINANCES_PLANNER_AI"] == "off" { args += ["--ai", "off"] }
        run(args) { data in
            self.ready = data["ready"] as? Bool == true
            self.reply(data["reply"] as? String ?? "")
            if data["agent"] != nil { self.agentStarted(data) }
        }
    }

    /// The consent summary is read back in full; Start stays disabled until the box is checked.
    @objc func startAgent() {
        guard ready, let id = sessionID, window.attachedSheet == nil else { return }
        let understood = PanelKit.checkbox("I understand this is a simulation with pretend money, what this agent will do, and how it can lose.")
        let alert = NSAlert()
        alert.messageText = "Start this agent?"
        alert.informativeText = lastReply
        alert.accessoryView = PanelKit.form([("", understood)])
        let start = alert.addButton(withTitle: "Start Agent")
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
            self.append("You", "I understand. Start the agent.")
            self.run(["accept", "--id", String(id), "--text", "I understand"]) { data in
                self.reply(data["reply"] as? String ?? "Agent started.")
                self.agentStarted(data)
            }
        }
    }

    private weak var consentButton: NSButton?

    @objc func consentToggled(_ sender: NSButton) {
        consentButton?.isEnabled = sender.state == .on
    }

    private func agentStarted(_ data: [String: Any]) {
        ready = false
        updateControls()
        owner.plannerStartedAgent(source: data["source"] as? String ?? "fixture")
    }

    @objc func speakLast() { owner.speech.speak(lastReply) }
}
