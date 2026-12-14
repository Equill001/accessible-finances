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
    private let queue: DispatchQueue
    var database: String
    let appId: String

    init(database: String, appId: String = "accessible-finances") {
        self.database = database
        self.appId = appId
        self.queue = DispatchQueue(label: "org.accessible-finances.lab.\(appId)")
    }

    func run(_ args: [String], input: Data? = nil, completion: @escaping (Result<[String: Any], Error>) -> Void) {
        let database = self.database
        let appId = self.appId
        queue.async {
            let result = Result { () -> [String: Any] in
                guard let script = Bundle.main.url(forResource: "lab", withExtension: "py") else {
                    throw LabError(message: "The app is missing its bundled laboratory script.")
                }
                let process = Process()
                process.executableURL = URL(fileURLWithPath: "/usr/bin/python3")
                // -I: ignore the user's Python environment. -B: never write into the signed app bundle.
                var options = ["--app-id", appId, "--database", database, "--json"]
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

protocol LabHost: AnyObject {
    var lab: LabBridge { get }
    var speech: SuiteSpeech { get }
    func plannerStartedAgent(source key: String)
}

extension LabHost {
    func plannerStartedAgent(source key: String) {}
}

/// Shared building blocks for the secondary and household windows: the same black, bold,
/// VoiceOver-labelled controls as the main window.
enum PanelKit {
    static func button(_ title: String, _ target: AnyObject, _ action: Selector) -> NSButton {
        let control = ArchiveActionButton(title: title, target: target, action: action)
        control.focusRingType = .exterior
        control.setAccessibilityRole(.button)
        control.setAccessibilityLabel(title)
        return control
    }

    static func heading(_ title: String) -> NSTextField {
        let label = NSTextField(labelWithString: title)
        label.font = .preferredFont(forTextStyle: .title2)
        label.setAccessibilityRole(.staticText)
        return label
    }

    static func row(_ views: [NSView]) -> NSStackView {
        let stack = NSStackView(views: views)
        stack.orientation = .horizontal
        stack.spacing = 8
        return stack
    }

    static func readingArea(_ text: NSTextView, label: String) -> NSScrollView {
        text.frame = NSRect(x: 0, y: 0, width: 800, height: 200)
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
        scroll.heightAnchor.constraint(greaterThanOrEqualToConstant: 120).isActive = true
        return scroll
    }

    static func field(_ value: String, label: String, secure: Bool = false) -> NSTextField {
        let control = secure ? NSSecureTextField(string: value) : NSTextField(string: value)
        control.setAccessibilityLabel(label)
        control.font = .boldSystemFont(ofSize: CGFloat(ArchiveAppearance.points()))
        control.frame.size = NSSize(width: 420, height: CGFloat(ArchiveAppearance.points()) * 1.6)
        return control
    }

    static func checkbox(_ title: String, on: Bool = false) -> NSButton {
        let box = NSButton(checkboxWithTitle: title, target: nil, action: nil)
        box.state = on ? .on : .off
        box.setAccessibilityLabel(title)
        return box
    }

    static func form(_ rows: [(String, NSView)]) -> NSView {
        let stack = NSStackView()
        stack.orientation = .vertical
        stack.alignment = .leading
        stack.spacing = 6
        for (title, control) in rows {
            if !title.isEmpty { stack.addArrangedSubview(NSTextField(labelWithString: title)) }
            stack.addArrangedSubview(control)
            control.widthAnchor.constraint(equalToConstant: 420).isActive = true
        }
        stack.frame.size = stack.fittingSize
        return stack
    }

    /// Black root view holding a vertical stack, with every listed view stretched to full width.
    static func install(_ views: [NSView], fullWidth: [NSView], in window: NSWindow) -> NSStackView {
        let content = NSStackView(views: views)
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
        for view in fullWidth { view.widthAnchor.constraint(equalTo: content.widthAnchor).isActive = true }
        return content
    }

    static func announce(_ message: String, in window: NSWindow) {
        NSAccessibility.post(element: window, notification: .announcementRequested, userInfo: [
            .announcement: message, .priority: NSAccessibilityPriorityLevel.high.rawValue,
        ])
    }

    static func setText(_ value: String, in view: NSTextView, scrollToEnd: Bool = false) {
        view.string = value
        ArchiveAppearance.styleAnswer(view)
        if scrollToEnd { view.scrollToEndOfDocument(nil) }
    }
}
