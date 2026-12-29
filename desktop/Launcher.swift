import Cocoa
import WebKit

final class App: NSObject, NSApplicationDelegate, WKScriptMessageHandler {
    var window: NSWindow!
    var web: WKWebView!
    var server: Process?
    let url = URL(string: "http://127.0.0.1:8767")!
    func applicationDidFinishLaunching(_ notification: Notification) {
        let config = WKWebViewConfiguration()
        config.websiteDataStore = .nonPersistent()
        config.userContentController.add(self, name: "clipboard")
        web = WKWebView(frame: .zero, configuration: config)
        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1050, height: 850), styleMask: [.titled,.closable,.miniaturizable,.resizable], backing: .buffered, defer: false)
        window.title = "Agent Remote Keyboard"
        window.contentView = web
        window.center(); window.makeKeyAndOrderFront(nil)
        let menu = NSMenu()
        let appMenu = NSMenuItem(); menu.addItem(appMenu)
        let submenu = NSMenu(); submenu.addItem(withTitle: "Quit Agent Remote Keyboard", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q"); appMenu.submenu = submenu
        let edit = NSMenuItem(); menu.addItem(edit); edit.submenu = NSMenu(title: "Edit")
        for (name, key, selector) in [("Copy","c","copy:"),("Paste","v","paste:"),("Select All","a","selectAll:")] { edit.submenu?.addItem(withTitle: name, action: Selector(selector), keyEquivalent: key) }
        NSApp.mainMenu = menu; NSApp.activate(ignoringOtherApps: true)
        guard let repo = Bundle.main.object(forInfoDictionaryKey: "AgentRepository") as? String else { return }
        let process = Process(); process.executableURL = URL(fileURLWithPath: repo + "/.venv/bin/python")
        process.arguments = [repo + "/desktop/agent_keyboard.py", "app", "--no-open"]
        process.standardOutput = FileHandle.nullDevice; process.standardError = FileHandle.nullDevice
        do { try process.run(); server = process } catch {
            let alert = NSAlert(); alert.messageText = "Could not start the keyboard service"; alert.informativeText = "Run the repository's desktop setup, then reopen the app."; alert.runModal(); return
        }
        loadWhenReady(attempt: 0)
    }
    func loadWhenReady(attempt: Int) {
        URLSession.shared.dataTask(with: url) { _, response, _ in
            DispatchQueue.main.async {
                if self.server?.isRunning != true { let alert = NSAlert(); alert.messageText = "Keyboard service stopped"; alert.informativeText = "Close other copies of the app and check the repository environment."; alert.runModal(); return }
                if (response as? HTTPURLResponse)?.statusCode == 200 { self.web.load(URLRequest(url: self.url)) }
                else if attempt < 30 { DispatchQueue.main.asyncAfter(deadline: .now()+0.2) { self.loadWhenReady(attempt: attempt+1) } }
                else { let alert = NSAlert(); alert.messageText = "Keyboard service did not start"; alert.informativeText = "Port 8767 may be occupied. Close other instances and retry."; alert.runModal() }
            }
        }.resume()
    }
    func userContentController(_ userContentController: WKUserContentController, didReceive message: WKScriptMessage) {
        guard message.name == "clipboard", message.frameInfo.isMainFrame,
              message.frameInfo.securityOrigin.host == "127.0.0.1", message.frameInfo.securityOrigin.port == 8767 else { return }
        let text = NSPasteboard.general.string(forType: .string) ?? ""
        guard let data = try? JSONSerialization.data(withJSONObject: [text]), let json = String(data: data, encoding: .utf8) else { return }
        web.evaluateJavaScript("window.receiveClipboard((" + json + ")[0])", completionHandler: nil)
    }
    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }
    func applicationWillTerminate(_ notification: Notification) { server?.terminate() }
}
let app = NSApplication.shared
let delegate = App()
app.delegate = delegate
app.setActivationPolicy(.regular)
app.run()
