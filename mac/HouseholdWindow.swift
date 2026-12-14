import AppKit
import UniformTypeIdentifiers

/// Household budget and benefits: import a bank's CSV statement, read the monthly summary,
/// set budgets, fix categories, and check benefit limits. Everything stays on this Mac in a
/// private household database.
final class HouseholdWindow: NSObject, NSWindowDelegate {
    let window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 900, height: 780),
                          styleMask: [.titled, .closable, .resizable, .miniaturizable],
                          backing: .buffered, defer: false)
    let summary = ReadingTextView()
    let benefits = ReadingTextView()
    let monthMenu = NSPopUpButton(frame: .zero, pullsDown: false)
    let feedback = NSTextField(wrappingLabelWithString: "")
    lazy var importButton = PanelKit.button("Import Bank Statement…", self, #selector(importStatement))
    lazy var benefitsButton = PanelKit.button("Benefits Settings…", self, #selector(benefitsSettings))
    lazy var budgetButton = PanelKit.button("Set a Budget…", self, #selector(setBudget))
    lazy var ruleButton = PanelKit.button("Fix a Category…", self, #selector(fixCategory))
    lazy var speakButton = PanelKit.button("Speak Summary", self, #selector(speakSummary))

    let lab: LabBridge
    let speech: SuiteSpeech
    private var pending = 0
    var busy: Bool { pending > 0 }
    private(set) var loaded = false
    private(set) var months: [String] = []
    private var categories: [String] = []
    private var profile: [String: Any] = [:]

    init(lab: LabBridge, speech: SuiteSpeech) {
        self.lab = lab
        self.speech = speech
        super.init()
        build()
    }

    private func build() {
        window.title = "Household Budget and Benefits"
        window.minSize = NSSize(width: 600, height: 560)
        window.isReleasedWhenClosed = false
        window.delegate = self
        window.tabbingMode = .disallowed
        feedback.setAccessibilityLabel("Latest household result")
        monthMenu.setAccessibilityLabel("Month")
        monthMenu.target = self
        monthMenu.action = #selector(monthChanged)
        let note = NSTextField(wrappingLabelWithString:
            "Your real household money, read from statements you download. Nothing connects to your bank, "
            + "and this information never leaves this Mac.")
        let summaryScroll = PanelKit.readingArea(summary, label: "Monthly summary")
        let benefitsScroll = PanelKit.readingArea(benefits, label: "Benefits check")
        _ = PanelKit.install([note, PanelKit.row([importButton, benefitsButton, budgetButton]),
                              PanelKit.row([ruleButton, speakButton]),
                              PanelKit.row([NSTextField(labelWithString: "Month:"), monthMenu]), feedback,
                              PanelKit.heading("Monthly Summary"), summaryScroll,
                              PanelKit.heading("Benefits Check"), benefitsScroll],
                             fullWidth: [note, feedback, summaryScroll, benefitsScroll], in: window)
        benefitsScroll.heightAnchor.constraint(equalTo: summaryScroll.heightAnchor).isActive = true
        let order: [NSView] = [importButton, benefitsButton, budgetButton, ruleButton, speakButton, monthMenu,
                               summary, benefits]
        for (index, view) in order.enumerated() { view.nextKeyView = order[(index + 1) % order.count] }
        window.initialFirstResponder = importButton
        ArchiveAppearance.prepare(window)
    }

    func show() {
        if !window.isVisible { window.center() }
        window.makeKeyAndOrderFront(nil)
        window.makeFirstResponder(importButton)
        reload()
    }

    func announce(_ message: String) {
        feedback.stringValue = message
        PanelKit.announce(message, in: window)
    }

    private func say(_ message: String) {
        announce(message)
    }

    func reload(month: String? = nil) {
        var args = ["household", "summary"]
        if let month { args += ["--month", month] }
        pending += 2
        lab.run(args) { result in
            self.pending = max(0, self.pending - 1)
            switch result {
            case .success(let data):
                PanelKit.setText(data["text"] as? String ?? "", in: self.summary)
                self.months = data["months"] as? [String] ?? []
                self.categories = (data["categories"] as? [String: Any]).map { Array($0.keys).sorted() } ?? []
                self.monthMenu.removeAllItems()
                self.monthMenu.addItems(withTitles: self.months)
                if let selected = data["month"] as? String { self.monthMenu.selectItem(withTitle: selected) }
                self.monthMenu.isEnabled = !self.months.isEmpty
                self.loaded = true
            case .failure(let error):
                self.say(error.localizedDescription)
            }
        }
        lab.run(["household", "benefits"]) { result in
            self.pending = max(0, self.pending - 1)
            if case .success(let data) = result {
                PanelKit.setText(data["text"] as? String ?? "", in: self.benefits)
                self.profile = data["profile"] as? [String: Any] ?? [:]
            }
        }
    }

    @objc func monthChanged() {
        guard let month = monthMenu.titleOfSelectedItem else { return }
        reload(month: month)
    }

    @objc func importStatement() {
        guard window.attachedSheet == nil else { return }
        let panel = NSOpenPanel()
        panel.message = "Choose a CSV statement downloaded from your bank's website."
        panel.allowedContentTypes = [.commaSeparatedText, .plainText]
        panel.allowsMultipleSelection = false
        panel.beginSheetModal(for: window) { response in
            guard response == .OK, let url = panel.url else { return }
            DispatchQueue.main.async { self.confirmImport(url) }
        }
    }

    private func confirmImport(_ url: URL) {
        let account = PanelKit.field("Checking", label: "Account name")
        let positive = PanelKit.checkbox("This statement shows spending as positive numbers")
        let alert = NSAlert()
        alert.messageText = "Import \(url.lastPathComponent)?"
        alert.informativeText = "Transactions already imported are skipped, so importing the same file twice is safe. "
            + "After importing, I will read back the largest amounts so you can check that money in and money out "
            + "are the right way round."
        alert.accessoryView = PanelKit.form([("Account name", account), ("", positive)])
        alert.addButton(withTitle: "Import")
        alert.addButton(withTitle: "Cancel")
        ArchiveAppearance.styleSheet(alert.window)
        alert.window.initialFirstResponder = account
        alert.beginSheetModal(for: window) { response in
            guard response == .alertFirstButtonReturn else { return }
            var args = ["household", "import", "--file", url.path, "--account", account.stringValue]
            if positive.state == .on { args.append("--spending-positive") }
            self.lab.run(args) { result in
                switch result {
                case .success(let data): self.say(data["message"] as? String ?? "Imported.")
                case .failure(let error): self.say(error.localizedDescription)
                }
                self.reload()
            }
        }
    }

    @objc func benefitsSettings() {
        guard window.attachedSheet == nil else { return }
        let flag = { (key: String) in self.profile[key] as? Bool == true }
        let money = { (key: String) in self.profile[key] as? String ?? "" }
        let ssi = PanelKit.checkbox("I receive SSI (Supplemental Security Income)", on: flag("ssi"))
        let ssdi = PanelKit.checkbox("I receive SSDI (Social Security Disability Insurance)", on: flag("ssdi"))
        let medicaid = PanelKit.checkbox("I have Medicaid", on: flag("medicaid"))
        let able = PanelKit.checkbox("I have an ABLE account", on: flag("able"))
        let couple = PanelKit.checkbox("I receive SSI as a couple", on: flag("couple"))
        let blind = PanelKit.checkbox("I am legally blind (higher SSDI work limit)", on: flag("blind"))
        let resources = PanelKit.field(money("countable_resources"),
                                       label: "Money in bank accounts and investments, not counting ABLE")
        let earnings = PanelKit.field(money("monthly_work_earnings"), label: "Work earnings per month, before tax")
        let alert = NSAlert()
        alert.messageText = "Benefits Settings"
        alert.informativeText = "These answers stay on this Mac. They only change the benefits check. "
            + "Leave the amounts blank if you prefer."
        alert.accessoryView = PanelKit.form([("", ssi), ("", ssdi), ("", medicaid), ("", able), ("", couple),
                                             ("", blind),
                                             ("Money in bank accounts and investments, not counting ABLE", resources),
                                             ("Work earnings per month, before tax", earnings)])
        alert.addButton(withTitle: "Save")
        alert.addButton(withTitle: "Cancel")
        ArchiveAppearance.styleSheet(alert.window)
        alert.window.initialFirstResponder = ssi
        alert.beginSheetModal(for: window) { response in
            guard response == .alertFirstButtonReturn else { return }
            var args = ["household", "profile"]
            for (key, box) in [("ssi", ssi), ("ssdi", ssdi), ("medicaid", medicaid), ("able", able),
                               ("couple", couple), ("blind", blind)] {
                args += ["--set", "\(key)=\(box.state == .on ? "yes" : "no")"]
            }
            args += ["--set", "countable_resources=\(resources.stringValue)",
                     "--set", "monthly_work_earnings=\(earnings.stringValue)"]
            self.lab.run(args) { result in
                switch result {
                case .success(let data): self.say(data["message"] as? String ?? "Saved.")
                case .failure(let error): self.say(error.localizedDescription)
                }
                self.reload(month: self.monthMenu.titleOfSelectedItem)
            }
        }
    }

    private static let commonCategories = ["Housing", "Utilities", "Groceries", "Dining", "Transport", "Health",
                                           "Subscriptions", "Insurance", "Shopping", "Fees and interest",
                                           "Other spending"]

    @objc func setBudget() {
        guard window.attachedSheet == nil else { return }
        let category = NSPopUpButton(frame: .zero, pullsDown: false)
        category.addItems(withTitles: Array(Set(Self.commonCategories + categories)).sorted())
        category.setAccessibilityLabel("Category")
        let amount = PanelKit.field("", label: "Monthly budget in dollars")
        let alert = NSAlert()
        alert.messageText = "Set a monthly budget"
        alert.informativeText = "The summary will say how much of it is used and how much is left. Enter 0 to remove a budget."
        alert.accessoryView = PanelKit.form([("Category", category), ("Monthly budget in dollars", amount)])
        alert.addButton(withTitle: "Save")
        alert.addButton(withTitle: "Cancel")
        ArchiveAppearance.styleSheet(alert.window)
        alert.window.initialFirstResponder = category
        alert.beginSheetModal(for: window) { response in
            guard response == .alertFirstButtonReturn, let name = category.titleOfSelectedItem else { return }
            self.lab.run(["household", "budget", "--category", name, "--amount", amount.stringValue]) { result in
                switch result {
                case .success(let data): self.say(data["message"] as? String ?? "Saved.")
                case .failure(let error): self.say(error.localizedDescription)
                }
                self.reload(month: self.monthMenu.titleOfSelectedItem)
            }
        }
    }

    @objc func fixCategory() {
        guard window.attachedSheet == nil else { return }
        let pattern = PanelKit.field("", label: "Words in the description, for example kroger")
        let category = PanelKit.field("", label: "Category name, for example Groceries")
        let alert = NSAlert()
        alert.messageText = "Fix a category"
        alert.informativeText = "Every transaction whose description contains these words, now and in future "
            + "imports, will use this category."
        alert.accessoryView = PanelKit.form([("Words in the description", pattern), ("Category", category)])
        alert.addButton(withTitle: "Save")
        alert.addButton(withTitle: "Cancel")
        ArchiveAppearance.styleSheet(alert.window)
        alert.window.initialFirstResponder = pattern
        alert.beginSheetModal(for: window) { response in
            guard response == .alertFirstButtonReturn else { return }
            self.lab.run(["household", "rule", "--pattern", pattern.stringValue,
                          "--category", category.stringValue]) { result in
                switch result {
                case .success(let data): self.say(data["message"] as? String ?? "Saved.")
                case .failure(let error): self.say(error.localizedDescription)
                }
                self.reload(month: self.monthMenu.titleOfSelectedItem)
            }
        }
    }

    @objc func speakSummary() { speech.speak(summary.string + "\n\n" + benefits.string) }
}
