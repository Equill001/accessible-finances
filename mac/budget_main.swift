import AppKit

@main
enum BudgetMain {
    static func main() {
        let app = NSApplication.shared
        let controller = BudgetAppDelegate()
        app.setActivationPolicy(.regular)
        app.delegate = controller
        #if BUDGET_SMOKE_TEST
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.3) { runBudgetSmokeTest(controller) }
        #endif
        app.run()
    }
}
