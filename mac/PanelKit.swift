import AppKit

/// Shared building blocks for the Planner and Household windows: the same black, bold,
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
