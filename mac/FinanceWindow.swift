import AppKit

/// Read-only text area where Tab moves focus instead of inserting a tab.
final class ReadingTextView: NSTextView {
    override func keyDown(with event: NSEvent) {
        if event.keyCode == 48 && event.modifierFlags.intersection([.control, .option, .command]).isEmpty {
            if event.modifierFlags.contains(.shift) {
                window?.selectPreviousKeyView(self)
            } else {
                window?.selectNextKeyView(self)
            }
            return
        }
        super.keyDown(with: event)
    }
}

struct LabError: LocalizedError {
    let message: String
    var errorDescription: String? { message }
}

/// Runs the bundled Python laboratory (`lab.py --json`). All accounting stays in Python.
final class LabBridge {
    private let queue = DispatchQueue(label: "org.accessible-finances.lab")
    var database: String

    init(database: String) { self.database = database }

    func run(_ args: [String], input: Data? = nil, completion: @escaping (Result<[String: Any], Error>) -> Void) {
        let database = self.database
        queue.async {
            let result = Result { () -> [String: Any] in
                guard let script = Bundle.main.url(forResource: "lab", withExtension: "py") else {
                    throw LabError(message: "The app is missing its bundled laboratory script.")
                }
                let process = Process()
                process.executableURL = URL(fileURLWithPath: "/usr/bin/python3")
                // -I: ignore the user's Python environment. -B: never write into the signed app bundle.
                var options = ["--database", database, "--json"]
                if let state = ProcessInfo.processInfo.environment["ACCESSIBLE_FINANCES_RECORDER_STATE"] {
                    options += ["--recorder-state", state]  // tests use a disposable recorder folder
                }
                process.arguments = ["-I", "-B", script.path] + options + args
                let output = Pipe(), errors = Pipe()
                process.standardOutput = output
                process.standardError = errors
                let feed = Pipe()
                process.standardInput = feed
                try process.run()
                if let input { feed.fileHandleForWriting.write(input) }
                try? feed.fileHandleForWriting.close()
                let data = output.fileHandleForReading.readDataToEndOfFile()
                let problem = errors.fileHandleForReading.readDataToEndOfFile()
                process.waitUntilExit()
                guard process.terminationStatus == 0 else {
                    if let reply = try? JSONSerialization.jsonObject(with: problem) as? [String: Any],
                       let message = reply["error"] as? String {
                        throw LabError(message: message)
                    }
                    let text = String(decoding: problem, as: UTF8.self).trimmingCharacters(in: .whitespacesAndNewlines)
                    throw LabError(message: text.isEmpty ? "The laboratory stopped unexpectedly." : text)
                }
                guard let reply = try JSONSerialization.jsonObject(with: data) as? [String: Any] else {
                    throw LabError(message: "The laboratory returned an unreadable reply.")
                }
                return reply
            }
            DispatchQueue.main.async { completion(result) }
        }
    }
}

/// One market source the window can show.
private struct Source {
    let key: String
    let title: String
}

private let sources = [
    Source(key: "fixture", title: "Practice data (synthetic, offline)"),
    Source(key: "live", title: "Live public prices (Coinbase and Kalshi)"),
    Source(key: "replay", title: "Replayed recordings"),
]

private let groups: [(key: String, title: String)] = [
    ("crypto", "Bitcoin trades using Bitcoin information"),
    ("prediction", "Prediction trades using prediction information"),
    ("crypto-informed", "Bitcoin trades using both markets"),
    ("prediction-informed", "Prediction trades using both markets"),
    ("hybrid", "Trades in both markets using both markets"),
    ("cash", "Benchmark holding cash"),
    ("passive", "Benchmark holding Bitcoin"),
]

final class FinanceWindow: NSObject, NSApplicationDelegate {
    let window = NSWindow(
        contentRect: NSRect(x: 0, y: 0, width: 960, height: 820),
        styleMask: [.titled, .closable, .miniaturizable, .resizable],
        backing: .buffered, defer: false
    )
    let statusLine = NSTextField(wrappingLabelWithString: "Simulation only. No real money is used.")
    let feedback = NSTextField(wrappingLabelWithString: "")
    let sourceMenu = NSPopUpButton(frame: .zero, pullsDown: false)
    let market = ReadingTextView()
    let agents = ReadingTextView()
    let records = ReadingTextView()
    lazy var recordButton = button("Record Next Observation", #selector(recordNext))
    lazy var runAllButton = button("Run Practice Series", #selector(runPracticeSeries))
    lazy var liveButton = button("Keep Recording Live Prices", #selector(toggleLiveRecording))
    lazy var newAgentButton = button("New Agent…", #selector(newAgent))
    lazy var compareButton = button("Start Comparison…", #selector(startComparison))
    lazy var controlsButton = button("Agent Controls…", #selector(agentControls))
    lazy var pauseAllButton = button("Pause All Agents", #selector(pauseAll))
    lazy var exportButton = button("Export Results…", #selector(exportResults))
    lazy var speech = FinanceSpeech()

    let lab: LabBridge
    private var pending = 0
    var busy: Bool { pending > 0 }
    private var liveAllowed = false
    private var liveTimer: Timer?
    private var liveFailures = 0
    private var sizeTimer: Timer?
    private(set) var lastAgents: [[String: Any]] = []
    private(set) var recorderSummary = "Background recorder status unknown."
    private var recorderInfo: [String: Any] = [:]
    lazy var planner = PlannerWindow(owner: self)
    lazy var household = HouseholdWindow(owner: self)
    lazy var strategy = StrategyWindow(owner: self)

    static let experimentsFolder = FileManager.default.homeDirectoryForCurrentUser
        .appendingPathComponent("Library/Application Support/Accessible Finances/Experiments")
    private static let experimentKey = "FinancesExperimentPath"

    override init() {
        let environment = ProcessInfo.processInfo.environment
        let saved = UserDefaults.standard.string(forKey: Self.experimentKey)
        let fallback = Self.experimentsFolder.appendingPathComponent("First experiment.sqlite3").path
        lab = LabBridge(database: environment["ACCESSIBLE_FINANCES_DATABASE"] ?? saved ?? fallback)
        super.init()
    }

    var source: String { sources[max(0, sourceMenu.indexOfSelectedItem)].key }
    var experimentName: String {
        (URL(fileURLWithPath: lab.database).lastPathComponent as NSString).deletingPathExtension
    }

    // MARK: Lifecycle

    func applicationDidFinishLaunching(_ notification: Notification) {
        buildWindow()
        buildMenus()
        ArchiveAppearance.prepare(window)
        window.center()
        window.makeKeyAndOrderFront(nil)
        window.makeFirstResponder(recordButton)
        NSApp.activate(ignoringOtherApps: true)
        refresh()
        sizeTimer = Timer.scheduledTimer(withTimeInterval: 3, repeats: true) { _ in
            ArchiveAppearance.refreshSharedSize()
        }
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }

    func applicationWillTerminate(_ notification: Notification) {
        liveTimer?.invalidate()
    }

    // MARK: Layout

    private func button(_ title: String, _ action: Selector) -> NSButton {
        let control = ArchiveActionButton(title: title, target: self, action: action)
        control.focusRingType = .exterior
        control.setAccessibilityRole(.button)
        control.setAccessibilityLabel(title)
        return control
    }

    private func row(_ views: [NSView]) -> NSStackView {
        let stack = NSStackView(views: views)
        stack.orientation = .horizontal
        stack.spacing = 8
        return stack
    }

    private func heading(_ title: String) -> NSTextField {
        let label = NSTextField(labelWithString: title)
        label.font = .preferredFont(forTextStyle: .title2)
        label.setAccessibilityRole(.staticText)
        return label
    }

    private func readingArea(_ text: NSTextView, label: String) -> NSScrollView {
        text.frame = NSRect(x: 0, y: 0, width: 800, height: 160)
        text.isEditable = false
        text.isSelectable = true
        text.isRichText = false
        text.isVerticallyResizable = true
        text.autoresizingMask = [.width]
        text.textContainer?.widthTracksTextView = true
        text.font = .preferredFont(forTextStyle: .body)
        text.textContainerInset = NSSize(width: 8, height: 8)
        text.string = "Loading…"
        text.setAccessibilityRole(.textArea)
        text.setAccessibilityLabel(label)
        let scroll = NSScrollView()
        scroll.documentView = text
        scroll.hasVerticalScroller = true
        scroll.borderType = .bezelBorder
        scroll.heightAnchor.constraint(greaterThanOrEqualToConstant: 90).isActive = true
        return scroll
    }

    private func buildWindow() {
        window.title = "Accessible Finances"
        window.minSize = NSSize(width: 640, height: 640)
        window.tabbingMode = .disallowed
        statusLine.font = .preferredFont(forTextStyle: .headline)
        feedback.font = .preferredFont(forTextStyle: .body)
        feedback.setAccessibilityLabel("Latest result")

        sourceMenu.addItems(withTitles: sources.map(\.title))
        sourceMenu.target = self
        sourceMenu.action = #selector(sourceChanged)
        sourceMenu.setAccessibilityLabel("Market source")
        let sourceLabel = NSTextField(labelWithString: "Market source:")

        let marketScroll = readingArea(market, label: "Market")
        let agentScroll = readingArea(agents, label: "Agents")
        let recordScroll = readingArea(records, label: "Recent records")
        let content = NSStackView(views: [
            statusLine,
            row([sourceLabel, sourceMenu]),
            row([recordButton, runAllButton, liveButton]),
            row([newAgentButton, compareButton, controlsButton]),
            row([pauseAllButton, exportButton]),
            feedback,
            heading("Market"), marketScroll,
            heading("Agents"), agentScroll,
            heading("Recent Records"), recordScroll,
        ])
        content.orientation = .vertical
        content.alignment = .leading
        content.spacing = 10
        content.translatesAutoresizingMaskIntoConstraints = false
        let root = NSView(frame: NSRect(origin: .zero, size: window.contentRect(forFrameRect: window.frame).size))
        root.wantsLayer = true
        root.layer?.backgroundColor = NSColor.black.cgColor
        root.addSubview(content)
        window.contentView = root
        NSLayoutConstraint.activate([
            content.leadingAnchor.constraint(equalTo: root.leadingAnchor, constant: 20),
            content.trailingAnchor.constraint(equalTo: root.trailingAnchor, constant: -20),
            content.topAnchor.constraint(equalTo: root.topAnchor, constant: 20),
            content.bottomAnchor.constraint(equalTo: root.bottomAnchor, constant: -20),
        ])
        for view in [statusLine, feedback, marketScroll, agentScroll, recordScroll] {
            view.widthAnchor.constraint(equalTo: content.widthAnchor).isActive = true
        }
        agentScroll.heightAnchor.constraint(equalTo: marketScroll.heightAnchor, multiplier: 1.6).isActive = true
        recordScroll.heightAnchor.constraint(equalTo: marketScroll.heightAnchor).isActive = true

        let order: [NSView] = [recordButton, runAllButton, liveButton, newAgentButton, compareButton,
                               controlsButton, pauseAllButton, exportButton, sourceMenu, market, agents, records]
        window.initialFirstResponder = recordButton
        for (index, view) in order.enumerated() {
            view.nextKeyView = order[(index + 1) % order.count]
        }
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
                if let action, responds(to: action) { entry.target = self }
            }
            item.submenu = submenu
            bar.addItem(item)
        }
        let cmd: NSEvent.ModifierFlags = [.command]
        let shiftCmd: NSEvent.ModifierFlags = [.command, .shift]
        menu("Accessible Finances", [
            ("About Accessible Finances", #selector(about), "", cmd),
            ("-", nil, "", cmd),
            ("Quit Accessible Finances", #selector(NSApplication.terminate(_:)), "q", cmd),
        ])
        menu("Edit", [
            ("Copy", #selector(NSText.copy(_:)), "c", cmd),
            ("Select All", #selector(NSText.selectAll(_:)), "a", cmd),
        ])
        menu("Lab", [
            ("Record Next Observation", #selector(recordNext), "r", cmd),
            ("Run Practice Series", #selector(runPracticeSeries), "r", shiftCmd),
            ("Keep Recording Live Prices", #selector(toggleLiveRecording), "l", cmd),
            ("-", nil, "", cmd),
            ("New Agent…", #selector(newAgent), "n", cmd),
            ("Start Comparison…", #selector(startComparison), "n", shiftCmd),
            ("Agent Controls…", #selector(agentControls), "k", cmd),
            ("Talk with the Planner…", #selector(openPlanner), "t", cmd),
            ("Describe a Strategy…", #selector(openStrategy), "d", cmd),
            ("Pause All Agents", #selector(pauseAll), ".", cmd),
            ("-", nil, "", cmd),
            ("Use Practice Data", #selector(usePractice), "7", cmd),
            ("Use Live Public Prices", #selector(useLive), "8", cmd),
            ("Use Replayed Recordings", #selector(useReplay), "9", cmd),
            ("-", nil, "", cmd),
            ("Focus Market", #selector(focusMarket), "1", cmd),
            ("Focus Agents", #selector(focusAgents), "2", cmd),
            ("Focus Recent Records", #selector(focusRecords), "3", cmd),
            ("Refresh", #selector(refreshNow), "r", [.command, .option]),
        ])
        menu("Experiment", [
            ("New Experiment…", #selector(newExperiment), "n", [.command, .option]),
            ("Open Experiment…", #selector(openExperiment), "o", cmd),
            ("Replay a Recording…", #selector(replayRecording), "", cmd),
            ("Export Results…", #selector(exportResults), "e", cmd),
            ("Judge the Experiment", #selector(judgeExperiment), "j", cmd),
            ("Shadow Order Check", #selector(shadowCheck), "j", [.command, .shift]),
            ("Running Costs…", #selector(runningCosts), "", cmd),
            ("-", nil, "", cmd),
            ("Background Recorder…", #selector(backgroundRecorder), "b", cmd),
            ("Check Accessibility Core", #selector(checkCore), "", cmd),
            ("Connect to Accessibility Core…", #selector(connectCore), "", cmd),
            ("Stop Sending Activity to Core", #selector(disconnectCore), "", cmd),
        ])
        menu("Household", [
            ("Household Budget and Benefits…", #selector(openHousehold), "h", shiftCmd),
        ])
        menu("View", [
            ("Larger Interface Size", #selector(largerText), "=", cmd),
            ("Smaller Interface Size", #selector(smallerText), "-", cmd),
            ("Default Interface Size", #selector(defaultText), "0", cmd),
            ("Interface Size…", #selector(showInterfaceSize), "", cmd),
        ])
        menu("Speech", [
            ("Speak Summary", #selector(speakSummary), "s", shiftCmd),
            ("Speak Briefing", #selector(speakBriefing), "b", shiftCmd),
            ("Speak Focused Area", #selector(speakFocused), "u", cmd),
            ("Stop Speech", #selector(stopSpeech), "u", shiftCmd),
            ("-", nil, "", cmd),
            ("Enable Personal Voice…", #selector(enablePersonalVoice), "", cmd),
            ("Choose Reading Voice…", #selector(chooseReadingVoice), "", cmd),
        ])
        NSApp.mainMenu = bar
    }

    // MARK: Feedback and refresh

    func announce(_ message: String) {
        feedback.stringValue = message
        NSAccessibility.post(element: window, notification: .announcementRequested, userInfo: [
            .announcement: message, .priority: NSAccessibilityPriorityLevel.high.rawValue,
        ])
    }

    private func setText(_ value: String, in view: NSTextView) {
        guard view.string != value else { return }
        let selection = view.selectedRange()
        view.string = value
        ArchiveAppearance.styleAnswer(view)
        if NSMaxRange(selection) <= view.string.utf16.count {
            view.setSelectedRange(selection)
        }
    }

    private func updateControls() {
        let practice = source == "fixture", live = source == "live"
        recordButton.isEnabled = !busy && (practice || live)
        runAllButton.isEnabled = !busy && practice
        liveButton.isEnabled = live || liveTimer != nil
        liveButton.title = liveTimer == nil ? "Keep Recording Live Prices" : "Stop Recording Live Prices"
        liveButton.setAccessibilityLabel(liveButton.title)
        newAgentButton.isEnabled = !busy && (practice || live)
        compareButton.isEnabled = !busy && (practice || live)
        controlsButton.isEnabled = !busy
        exportButton.isEnabled = !busy
        pauseAllButton.isEnabled = true  // the emergency stop is never disabled
        let recording = liveTimer == nil ? "" : " Recording live prices every minute while open."
        statusLine.stringValue = "Simulation only. No real money is used. Experiment: \(experimentName). "
            + "Source: \(sources[max(0, sourceMenu.indexOfSelectedItem)].title).\(recording) \(recorderShort)"
    }

    /// Run one laboratory command, then refresh the view. Only one command runs at a time,
    /// except Pause All, which is queued behind it and always runs.
    func perform(_ args: [String], emergency: Bool = false, then done: ((Result<[String: Any], Error>) -> Void)? = nil) {
        if busy && !emergency {
            announce("Please wait. The previous action is still running.")
            return
        }
        pending += 1
        updateControls()
        lab.run(args) { result in
            self.pending -= 1
            if let done {
                done(result)
            } else {
                switch result {
                case .success(let reply): self.announce(reply["message"] as? String ?? "Done.")
                case .failure(let error): self.announce(error.localizedDescription)
                }
            }
            self.refresh()
        }
    }

    private var recorderShort: String {
        guard recorderInfo["installed"] as? Bool == true else { return "Background recorder off." }
        return recorderInfo["paused"] as? Bool == true ? "Background recorder paused." : "Background recorder on."
    }

    func refresh() {
        updateControls()
        lab.run(["recorder", "status"]) { result in
            if case .success(let reply) = result {
                self.recorderInfo = reply
                self.recorderSummary = reply["text"] as? String ?? self.recorderSummary
                self.updateControls()
            }
        }
        lab.run(["status", "--source", source]) { result in
            switch result {
            case .success(let reply):
                self.lastAgents = reply["agents"] as? [[String: Any]] ?? []
                self.setText(reply["market_text"] as? String ?? "", in: self.market)
                self.setText(reply["report_text"] as? String ?? "", in: self.agents)
            case .failure(let error):
                self.setText("Market information is unavailable. \(error.localizedDescription)", in: self.market)
                self.setText("Agent records are unavailable.", in: self.agents)
            }
            self.updateControls()
        }
        lab.run(["records", "--limit", "40"]) { result in
            switch result {
            case .success(let reply):
                let rows = (reply["records"] as? [[String: Any]] ?? []).reversed().map { row -> String in
                    let time = (row["timestamp"] as? String ?? "").replacingOccurrences(of: "T", with: " ")
                    return "Agent \(row["agent_id"] ?? ""), \(row["kind"] ?? ""), \(time.prefix(19)) UTC. \(row["detail"] ?? "")"
                }
                self.setText(rows.isEmpty ? "No records yet." : "Newest first.\n" + rows.joined(separator: "\n"),
                             in: self.records)
            case .failure:
                self.setText("Records are unavailable.", in: self.records)
            }
        }
    }

    // MARK: Lab actions

    @objc func sourceChanged() {
        announce("Showing \(sources[sourceMenu.indexOfSelectedItem].title).")
        refresh()
    }

    private func select(_ key: String) {
        if let index = sources.firstIndex(where: { $0.key == key }) {
            sourceMenu.selectItem(at: index)
            sourceChanged()
        }
    }

    @objc func usePractice() { select("fixture") }
    @objc func useLive() { select("live") }
    @objc func useReplay() { select("replay") }

    @objc func recordNext() {
        switch source {
        case "fixture":
            perform(["tick", "--source", "fixture"])
        case "live":
            withLivePermission { self.perform(self.liveTickArgs, then: self.liveResult) }
        default:
            announce("Replayed recordings are fixed. Use Replay a Recording in the Experiment menu.")
        }
    }

    @objc func runPracticeSeries() {
        guard source == "fixture" else {
            announce("The practice series runs only with practice data. Press Command-7 to switch.")
            return
        }
        perform(["tick", "--source", "fixture", "--count", "10000"])
    }

    private var liveTickArgs: [String] { ["tick", "--source", "live", "--allow-spot", "--allow-prediction"] }

    private func liveResult(_ result: Result<[String: Any], Error>) {
        switch result {
        case .success(let reply):
            liveFailures = 0
            announce(reply["message"] as? String ?? "Recorded one live observation.")
        case .failure(let error):
            liveFailures += 1
            if liveTimer != nil && liveFailures >= 3 {
                stopLiveRecording()
                announce("Live recording stopped after three failed attempts. \(error.localizedDescription)")
            } else {
                announce(error.localizedDescription)
            }
        }
    }

    /// Live prices contact two public services. Ask once per app session before any contact.
    private func withLivePermission(_ action: @escaping () -> Void) {
        if liveAllowed {
            action()
            return
        }
        guard window.attachedSheet == nil else { return }
        let alert = NSAlert()
        alert.messageText = "Use live public prices?"
        alert.informativeText = "Accessible Finances will contact two public data services: Coinbase for "
            + "Bitcoin prices and Kalshi for prediction contracts. No account, password or key is used, and no "
            + "order can be placed. These services can see your internet address. Each quote is saved in this "
            + "experiment file. Permission lasts until you quit the app."
        alert.addButton(withTitle: "Allow for This Session")
        alert.addButton(withTitle: "Cancel")
        ArchiveAppearance.styleSheet(alert.window)
        alert.beginSheetModal(for: window) { response in
            guard response == .alertFirstButtonReturn else {
                self.announce("Live prices were not used.")
                return
            }
            self.liveAllowed = true
            action()
        }
    }

    @objc func toggleLiveRecording() {
        if liveTimer != nil {
            stopLiveRecording()
            announce("Stopped recording live prices.")
            return
        }
        guard source == "live" else {
            announce("Switch to live public prices first. Press Command-8.")
            return
        }
        withLivePermission { [self] in
            self.liveFailures = 0
            self.liveTimer = Timer.scheduledTimer(withTimeInterval: 60, repeats: true) { [weak self] _ in
                guard let self, !self.busy else { return }
                self.perform(self.liveTickArgs, then: self.liveResult)
            }
            self.announce("Recording live prices every minute while this app is open.")
            self.perform(self.liveTickArgs, then: self.liveResult)
        }
    }

    private func stopLiveRecording() {
        liveTimer?.invalidate()
        liveTimer = nil
        updateControls()
    }

    @objc func pauseAll() {
        stopLiveRecording()
        perform(["pause-all"], emergency: true)
    }

    private func field(_ value: String, label: String) -> NSTextField {
        let control = NSTextField(string: value)
        control.setAccessibilityLabel(label)
        control.font = .boldSystemFont(ofSize: CGFloat(ArchiveAppearance.points()))
        control.frame.size = NSSize(width: 420, height: CGFloat(ArchiveAppearance.points()) * 1.6)
        return control
    }

    private func form(_ rows: [(String, NSView)]) -> NSView {
        let stack = NSStackView()
        stack.orientation = .vertical
        stack.alignment = .leading
        stack.spacing = 6
        for (title, control) in rows {
            stack.addArrangedSubview(NSTextField(labelWithString: title))
            stack.addArrangedSubview(control)
            control.widthAnchor.constraint(equalToConstant: 420).isActive = true
        }
        stack.frame.size = stack.fittingSize
        return stack
    }

    @objc func newAgent() {
        guard source != "replay" else {
            announce("Agents for replays are created by Replay a Recording.")
            return
        }
        guard window.attachedSheet == nil else { return }
        let name = field("", label: "Agent name")
        let group = NSPopUpButton(frame: .zero, pullsDown: false)
        group.addItems(withTitles: groups.map(\.title))
        group.setAccessibilityLabel("Group")
        let capital = field("25", label: "Starting dollars")
        let loss = field("50", label: "Maximum loss percent")
        let start = NSButton(checkboxWithTitle: "Start the agent now", target: nil, action: nil)
        start.state = .on
        let alert = NSAlert()
        alert.messageText = "New simulated agent"
        alert.informativeText = "The agent uses pretend money with \(source == "live" ? "live public prices" : "practice data"). "
            + "It pauses, keeping its holdings, when its value falls by the maximum loss percent."
        alert.accessoryView = form([("Name", name), ("Group", group), ("Starting dollars", capital),
                                    ("Maximum loss percent", loss), ("", start)])
        alert.addButton(withTitle: "Create Agent")
        alert.addButton(withTitle: "Cancel")
        ArchiveAppearance.styleSheet(alert.window)
        alert.window.initialFirstResponder = name
        alert.beginSheetModal(for: window) { response in
            guard response == .alertFirstButtonReturn else { return }
            var args = ["create", "--source", self.source, "--name", name.stringValue,
                        "--cohort", groups[max(0, group.indexOfSelectedItem)].key,
                        "--capital", capital.stringValue, "--max-loss-pct", loss.stringValue]
            if start.state == .on { args.append("--start") }
            self.perform(args)
        }
    }

    @objc func startComparison() {
        guard source != "replay" else {
            announce("Replay a Recording starts its own comparison.")
            return
        }
        guard window.attachedSheet == nil else { return }
        let capital = field("25", label: "Starting dollars per agent")
        let kind = NSPopUpButton(frame: .zero, pullsDown: false)
        kind.addItems(withTitles: ["Fair value: compare Kalshi prices with Bitcoin's movements",
                                   "Momentum: buy after a rise, sell after a fall"])
        kind.setAccessibilityLabel("Strategy")
        let alert = NSAlert()
        alert.messageText = "Start a matched comparison"
        alert.informativeText = "Seven agents start with the same pretend money. Fair value runs three "
            + "cross-market agents, two random no-skill controls and two benchmarks: holding cash and holding Bitcoin. "
            + "Momentum runs five trading groups and the two benchmarks. Comparing them shows whether trading beat "
            + "luck and simply waiting."
        alert.accessoryView = form([("Strategy", kind), ("Starting dollars per agent", capital)])
        alert.addButton(withTitle: "Start Comparison")
        alert.addButton(withTitle: "Cancel")
        ArchiveAppearance.styleSheet(alert.window)
        alert.window.initialFirstResponder = kind
        alert.beginSheetModal(for: window) { response in
            guard response == .alertFirstButtonReturn else { return }
            self.beginComparison(capital: capital.stringValue,
                                 strategy: kind.indexOfSelectedItem == 1 ? "momentum" : "fairvalue")
        }
    }

    func beginComparison(capital: String, strategy: String = "fairvalue") {
        perform(["compare", "--source", source, "--capital", capital, "--strategy", strategy])
    }

    @objc func agentControls() {
        guard window.attachedSheet == nil else { return }
        let choices = lastAgents.filter { ($0["status"] as? String) != "terminated" }
        guard !choices.isEmpty else {
            announce("No active agents in this source. Create one with Command-N.")
            return
        }
        let picker = NSPopUpButton(frame: .zero, pullsDown: false)
        picker.setAccessibilityLabel("Agent")
        for agent in choices {
            picker.addItem(withTitle: "Agent \(agent["id"] ?? ""), \(agent["name"] ?? ""), \(agent["status"] ?? "")")
        }
        let alert = NSAlert()
        alert.messageText = "Agent controls"
        alert.informativeText = "Choose an agent, then start, pause or end it. Pausing keeps its holdings."
        alert.accessoryView = form([("Agent", picker)])
        alert.addButton(withTitle: "Start")
        alert.addButton(withTitle: "Pause")
        alert.addButton(withTitle: "End Agent…")
        alert.addButton(withTitle: "Cancel")
        ArchiveAppearance.styleSheet(alert.window)
        alert.window.initialFirstResponder = picker
        alert.beginSheetModal(for: window) { response in
            let agent = choices[max(0, picker.indexOfSelectedItem)]
            let id = "\(agent["id"] ?? "")"
            switch response {
            case .alertFirstButtonReturn: self.perform(["control", id, "running"])
            case .alertSecondButtonReturn: self.perform(["control", id, "paused"])
            case .alertThirdButtonReturn:
                DispatchQueue.main.async { self.confirmEnd(id: id, name: "\(agent["name"] ?? "")") }
            default: break
            }
        }
    }

    private func confirmEnd(id: String, name: String) {
        let alert = NSAlert()
        alert.messageText = "End agent \(id), \(name)?"
        alert.informativeText = "An ended agent cannot be restarted. Its records are kept for your research."
        alert.addButton(withTitle: "Cancel")
        alert.addButton(withTitle: "End Agent")
        ArchiveAppearance.styleSheet(alert.window)
        alert.beginSheetModal(for: window) { response in
            if response == .alertSecondButtonReturn { self.perform(["control", id, "terminated"]) }
        }
    }

    // MARK: Experiments

    private func useExperiment(_ path: String) {
        lab.database = path
        if ProcessInfo.processInfo.environment["ACCESSIBLE_FINANCES_DATABASE"] == nil {
            UserDefaults.standard.set(path, forKey: Self.experimentKey)
        }
        stopLiveRecording()
    }

    private func stamp() -> String {
        let format = DateFormatter()
        format.dateFormat = "yyyy-MM-dd HH.mm"
        return format.string(from: Date())
    }

    @objc func newExperiment() {
        try? FileManager.default.createDirectory(at: Self.experimentsFolder, withIntermediateDirectories: true)
        let dialog = NSSavePanel()
        dialog.title = "New Experiment"
        dialog.message = "Name a new experiment file. Existing experiments are never replaced."
        dialog.directoryURL = Self.experimentsFolder
        dialog.nameFieldStringValue = "Experiment \(stamp()).sqlite3"
        ArchiveAppearance.styleSheet(dialog)
        dialog.beginSheetModal(for: window) { response in
            guard response == .OK, let url = dialog.url else { return }
            if FileManager.default.fileExists(atPath: url.path) {
                self.announce("That experiment already exists and was not replaced. Use Open Experiment instead.")
                return
            }
            self.useExperiment(url.path)
            self.announce("Started experiment \(self.experimentName). Create agents or start a comparison.")
            self.refresh()
        }
    }

    @objc func openExperiment() {
        let dialog = NSOpenPanel()
        dialog.title = "Open Experiment"
        dialog.directoryURL = Self.experimentsFolder
        dialog.allowedContentTypes = []
        dialog.allowsOtherFileTypes = true
        dialog.canChooseDirectories = false
        ArchiveAppearance.styleSheet(dialog)
        dialog.beginSheetModal(for: window) { response in
            guard response == .OK, let url = dialog.url else { return }
            self.useExperiment(url.path)
            self.announce("Opened experiment \(self.experimentName).")
            self.refresh()
        }
    }

    @objc func replayRecording() {
        let chooser = NSOpenPanel()
        chooser.title = "Choose a Recording"
        chooser.message = "Choose a frames.jsonl file from an earlier export of live prices."
        chooser.canChooseDirectories = false
        ArchiveAppearance.styleSheet(chooser)
        chooser.beginSheetModal(for: window) { response in
            guard response == .OK, let recording = chooser.url else { return }
            try? FileManager.default.createDirectory(at: Self.experimentsFolder, withIntermediateDirectories: true)
            let target = Self.experimentsFolder.appendingPathComponent("Replay \(self.stamp()).sqlite3").path
            let previous = self.lab.database
            self.lab.database = target
            self.perform(["replay", recording.path, "--capital", "25"]) { result in
                switch result {
                case .success:
                    self.useExperiment(target)
                    self.select("replay")
                    self.announce("Replayed the recording into experiment \(self.experimentName) with seven $25 agents.")
                case .failure(let error):
                    self.lab.database = previous
                    self.announce("Replay failed. \(error.localizedDescription)")
                }
            }
        }
    }

    @objc func exportResults() {
        let dialog = NSOpenPanel()
        dialog.title = "Export Results"
        dialog.message = "Choose a folder. A new folder with the results is made inside it."
        dialog.canChooseFiles = false
        dialog.canChooseDirectories = true
        dialog.canCreateDirectories = true
        dialog.prompt = "Export Here"
        ArchiveAppearance.styleSheet(dialog)
        dialog.beginSheetModal(for: window) { response in
            guard response == .OK, let folder = dialog.url else { return }
            let target = folder.appendingPathComponent("\(self.experimentName) results \(self.stamp())")
            self.perform(["export", target.path]) { result in
                switch result {
                case .success: self.announce("Exported four files to the folder \(target.lastPathComponent).")
                case .failure(let error): self.announce("Export failed. \(error.localizedDescription)")
                }
            }
        }
    }

    @objc func backgroundRecorder() {
        guard window.attachedSheet == nil else { return }
        lab.run(["recorder", "status"]) { result in
            switch result {
            case .success(let reply):
                self.recorderInfo = reply
                self.recorderSummary = reply["text"] as? String ?? ""
                self.updateControls()
                self.showRecorderSheet()
            case .failure(let error):
                self.announce("Could not read the background recorder status. \(error.localizedDescription)")
            }
        }
    }

    private func showRecorderSheet() {
        let installed = recorderInfo["installed"] as? Bool == true
        let paused = recorderInfo["paused"] as? Bool == true
        let notifications = (recorderInfo["notifications"] as? [String: Any])?["notifications"] as? Bool ?? true
        let alert = NSAlert()
        alert.messageText = "Background Recorder"
        alert.informativeText = recorderSummary + (notifications
            ? " Notifications are on: you hear about repeated failures and loss limits right away, and get a daily briefing."
            : " Notifications are off.")
        let toggle = PanelKit.checkbox("Notify me about problems, and with a daily briefing after 9 AM", on: notifications)
        alert.accessoryView = PanelKit.form([("", toggle)])
        if !installed {
            alert.addButton(withTitle: "Turn On…")
        } else {
            alert.addButton(withTitle: paused ? "Resume" : "Pause")
            alert.addButton(withTitle: "Turn Off")
        }
        alert.addButton(withTitle: "Close")
        ArchiveAppearance.styleSheet(alert.window)
        alert.beginSheetModal(for: window) { response in
            if (toggle.state == .on) != notifications {
                self.lab.run(["recorder", toggle.state == .on ? "notify-on" : "notify-off"]) { result in
                    if case .success(let reply) = result { self.announce(reply["message"] as? String ?? "") }
                }
            }
            switch (installed, response) {
            case (false, .alertFirstButtonReturn):
                DispatchQueue.main.async { self.confirmRecorderInstall() }
            case (true, .alertFirstButtonReturn):
                self.perform(["recorder", paused ? "resume" : "pause"])
            case (true, .alertSecondButtonReturn):
                self.perform(["recorder", "uninstall"])
            default:
                break
            }
        }
    }

    private func confirmRecorderInstall() {
        let interval = NSPopUpButton(frame: .zero, pullsDown: false)
        let choices = [("Every minute", "60"), ("Every 5 minutes", "300"), ("Every 15 minutes", "900"), ("Every hour", "3600")]
        interval.addItems(withTitles: choices.map(\.0))
        interval.setAccessibilityLabel("How often to record")
        let alert = NSAlert()
        alert.messageText = "Turn on the background recorder?"
        alert.informativeText = "macOS will record live public prices into the experiment \(experimentName) while "
            + "you are signed in, even when this app is closed. Each recording contacts Coinbase and Kalshi without an "
            + "account or key, and running agents trade pretend money on it. No real order can be placed. Nothing is "
            + "recorded while the Mac sleeps. Pause All (Command-period) also pauses the recorder. Turn it off at any "
            + "time from this window."
        alert.accessoryView = form([("How often to record", interval)])
        alert.addButton(withTitle: "Turn On Recorder")
        alert.addButton(withTitle: "Cancel")
        ArchiveAppearance.styleSheet(alert.window)
        alert.window.initialFirstResponder = interval
        alert.beginSheetModal(for: window) { response in
            guard response == .alertFirstButtonReturn else { return }
            let seconds = choices[max(0, interval.indexOfSelectedItem)].1
            self.perform(["recorder", "install", "--interval", seconds, "--allow-spot", "--allow-prediction"])
        }
    }

    @objc func checkCore() {
        lab.run(["core"]) { result in
            switch result {
            case .success(let reply):
                var message = reply["message"] as? String ?? ""
                if let capabilities = reply["capabilities"] as? [String], !capabilities.isEmpty {
                    message += " Capabilities: \(capabilities.joined(separator: ", "))."
                }
                self.announce(message)
            case .failure(let error):
                self.announce("Accessibility Core check failed. \(error.localizedDescription)")
            }
        }
    }

    @objc func connectCore() {
        guard window.attachedSheet == nil else { return }
        lab.run(["core", "status"]) { result in
            let connected = ((try? result.get())?["activity"] as? [String: Any])?["connected"] as? Bool == true
            let token = PanelKit.field("", label: "Connection token from Accessibility Core", secure: true)
            let alert = NSAlert()
            alert.messageText = "Connect to Accessibility Core"
            alert.informativeText = (connected ? "Finances is sending its activity log to Core. " : "")
                + "In Accessibility Core, choose Core → Connect Accessible Finances…, copy the token, and paste it "
                + "here. Finances then sends Core its activity log: times, actions, outcomes and error types. It never "
                + "sends amounts, prices or experiment details. Finances keeps working if Core is off."
            alert.accessoryView = PanelKit.form([("Connection token", token)])
            alert.addButton(withTitle: "Connect")
            if connected { alert.addButton(withTitle: "Disconnect") }
            alert.addButton(withTitle: "Cancel")
            ArchiveAppearance.styleSheet(alert.window)
            alert.window.initialFirstResponder = token
            alert.beginSheetModal(for: self.window) { response in
                if response == .alertFirstButtonReturn {
                    let payload = try? JSONSerialization.data(withJSONObject: ["token": token.stringValue])
                    self.lab.run(["core", "connect"], input: payload) { result in
                        switch result {
                        case .success(let reply): self.announce(reply["message"] as? String ?? "Connected.")
                        case .failure(let error): self.announce(error.localizedDescription)
                        }
                    }
                } else if connected && response == .alertSecondButtonReturn {
                    self.perform(["core", "disconnect"])
                }
            }
        }
    }

    @objc func disconnectCore() { perform(["core", "disconnect"]) }

    /// Read the registered verdict aloud-ready: full text in a sheet, with a Speak button.
    @objc func judgeExperiment() {
        presentReport("judge", title: "Experiment Judge", speakTitle: "Speak Verdict", lead: "Verdict")
    }

    /// Orders a real bot would have sent, and whether paper fills were realistic. Never sends anything.
    @objc func shadowCheck() {
        presentReport("shadow", title: "Shadow Order Check", speakTitle: "Speak Report", lead: "Shadow check")
    }

    /// Run a report command for the current source; announce its key line and show the full text in a sheet.
    private func presentReport(_ command: String, title: String, speakTitle: String, lead: String) {
        guard window.attachedSheet == nil else { return }
        let judged = source == "fixture" || source == "replay" ? source : "live"
        lab.run([command, "--source", judged]) { result in
            switch result {
            case .success(let reply):
                let text = reply["text"] as? String ?? ""
                let alert = NSAlert()
                alert.messageText = title
                alert.informativeText = text
                alert.addButton(withTitle: "Close")
                alert.addButton(withTitle: speakTitle)
                ArchiveAppearance.styleSheet(alert.window)
                self.announce(text.components(separatedBy: "\n").first(where: { $0.hasPrefix(lead) })
                              ?? text.components(separatedBy: "\n").first ?? "")
                alert.beginSheetModal(for: self.window) { response in
                    if response == .alertSecondButtonReturn { self.speech.speak(text) }
                }
            case .failure(let error):
                self.announce("Could not run \(title). \(error.localizedDescription)")
            }
        }
    }

    @objc func runningCosts() {
        guard window.attachedSheet == nil else { return }
        lab.run(["costs"]) { result in
            guard case .success(let reply) = result else { return }
            let price = PanelKit.field(reply["price_per_kwh"] as? String ?? "0.18",
                                       label: "Electricity price, dollars per kilowatt-hour")
            let awake = PanelKit.checkbox("I keep this Mac awake only for the lab", on: (reply["awake_watts"] as? String ?? "0") != "0")
            let watts = PanelKit.field((reply["awake_watts"] as? String).flatMap { $0 == "0" ? nil : $0 } ?? "12",
                                       label: "Mac power while awake and idle, in watts")
            let alert = NSAlert()
            alert.messageText = "Running Costs"
            alert.informativeText = "The judge subtracts electricity from every agent, so you can tell whether it "
                + "earns more than it costs to run, like a crypto miner. Your electricity bill shows the price per "
                + "kilowatt-hour. A Mac Studio uses roughly 10 to 15 watts when awake and idle; only count it if the "
                + "Mac stays on just for the lab."
            alert.accessoryView = PanelKit.form([("Electricity price, dollars per kilowatt-hour", price), ("", awake),
                                                 ("Mac power while awake and idle, in watts", watts)])
            alert.addButton(withTitle: "Save")
            alert.addButton(withTitle: "Cancel")
            ArchiveAppearance.styleSheet(alert.window)
            alert.window.initialFirstResponder = price
            alert.beginSheetModal(for: self.window) { response in
                guard response == .alertFirstButtonReturn else { return }
                self.lab.run(["costs", "--price-per-kwh", price.stringValue,
                              "--awake-watts", awake.state == .on ? watts.stringValue : "0"]) { saved in
                    switch saved {
                    case .success(let data): self.announce(data["text"] as? String ?? "Saved.")
                    case .failure(let error): self.announce(error.localizedDescription)
                    }
                }
            }
        }
    }

    @objc func openPlanner() { planner.show() }
    @objc func openHousehold() { household.show() }
    @objc func openStrategy() { strategy.show() }

    /// Called by the Planner window after an agent starts: show that agent's source.
    func plannerStartedAgent(source key: String) {
        if key != source, let index = sources.firstIndex(where: { $0.key == key }) {
            sourceMenu.selectItem(at: index)
        }
        refresh()
    }

    @objc func speakBriefing() {
        lab.run(["briefing"]) { result in
            switch result {
            case .success(let reply):
                let text = reply["text"] as? String ?? ""
                self.feedback.stringValue = text
                self.speech.speak(text)
            case .failure(let error):
                self.announce("Could not prepare the briefing. \(error.localizedDescription)")
            }
        }
    }

    // MARK: Focus, view and speech

    @objc func focusMarket() { focus(market) }
    @objc func focusAgents() { focus(agents) }
    @objc func focusRecords() { focus(records) }
    @objc func refreshNow() {
        refresh()
        announce("Refreshed.")
    }

    private func focus(_ view: NSTextView) {
        window.makeFirstResponder(view)
        view.setSelectedRange(NSRange(location: 0, length: 0))
        view.scrollRangeToVisible(NSRange(location: 0, length: 0))
    }

    @objc func largerText() { ArchiveAppearance.setPoints(ArchiveAppearance.points() + 2) }
    @objc func smallerText() { ArchiveAppearance.setPoints(ArchiveAppearance.points() - 2) }
    @objc func defaultText() { ArchiveAppearance.setPoints(24) }

    @objc func showInterfaceSize() {
        guard window.attachedSheet == nil else { return }
        let alert = NSAlert()
        alert.messageText = "Interface Size"
        alert.informativeText = "Set the text size shared by Accessible Finances, Accessibility Core and Accessible Archive."
        alert.accessoryView = ArchiveAppearance.sizeControl()
        alert.addButton(withTitle: "Done")
        ArchiveAppearance.styleSheet(alert.window)
        alert.beginSheetModal(for: window)
    }

    @objc func speakSummary() {
        speech.speak([statusLine.stringValue, feedback.stringValue].filter { !$0.isEmpty }.joined(separator: " "))
    }

    @objc func speakFocused() {
        guard let area = window.firstResponder as? ReadingTextView else {
            announce("Move focus to the market, agents or records area to read it aloud.")
            return
        }
        let heading = area.accessibilityLabel().map { "\($0). " } ?? ""
        let selected = area.selectedRange()
        let text = area.string as NSString
        let content = selected.length > 0 && NSMaxRange(selected) <= text.length
            ? text.substring(with: selected) : area.string
        speech.speak(heading + content)
    }

    @objc func stopSpeech() { speech.stop() }
    @objc func enablePersonalVoice() { speech.authorize { [weak self] status in self?.announce(status) } }
    @objc func chooseReadingVoice() {
        guard window.attachedSheet == nil else { return }
        speech.chooseVoice(for: window)
    }

    @objc func about() {
        let alert = NSAlert()
        alert.messageText = "Accessible Finances"
        alert.informativeText = "A local, simulation-only research laboratory. It tests whether automated trading "
            + "can produce net value for people with disabilities and limited incomes, after every fee and cost. "
            + "Simulated results are not income and are not financial advice."
        alert.addButton(withTitle: "Close")
        ArchiveAppearance.styleSheet(alert.window)
        alert.beginSheetModal(for: window)
    }
}

extension FinanceWindow: NSMenuItemValidation {
    func validateMenuItem(_ menuItem: NSMenuItem) -> Bool {
        switch menuItem.action {
        case #selector(recordNext): return recordButton.isEnabled
        case #selector(runPracticeSeries): return runAllButton.isEnabled
        case #selector(toggleLiveRecording):
            menuItem.title = liveButton.title
            return liveButton.isEnabled
        case #selector(newAgent): return newAgentButton.isEnabled
        case #selector(startComparison): return compareButton.isEnabled
        case #selector(agentControls): return controlsButton.isEnabled
        case #selector(exportResults): return exportButton.isEnabled
        case #selector(stopSpeech): return speech.isSpeaking
        default: return true
        }
    }
}
