import AppKit

let app = NSApplication.shared
let controller = FinanceWindow()
app.setActivationPolicy(.regular)
app.delegate = controller
#if SMOKE_TEST
DispatchQueue.main.asyncAfter(deadline: .now() + 0.3) { runSmokeTest(controller) }
#endif
app.run()
