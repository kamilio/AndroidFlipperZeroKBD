import Cocoa

struct BridgeFailure: LocalizedError { let message: String; var errorDescription: String? { message } }
final class BridgeAPI {
    let base = "http://127.0.0.1:8767"
    let session = URLSession(configuration: .ephemeral)
    var token = ""
    var mock = CommandLine.arguments.contains("--ui-test")
    var mockCalls: [(String,[String:Any])] = []
    var mockConnected = false
    var mockPreferences: [String:Any] = [:]
    func bootstrap(_ done: @escaping (Bool)->Void) {
        if mock { done(true); return }
        session.dataTask(with: URL(string: base)!) { data, _, _ in
            let page = String(data: data ?? Data(), encoding: .utf8) ?? ""
            let pattern = "const token='([^']+)'"
            let match = try? NSRegularExpression(pattern: pattern).firstMatch(in: page, range: NSRange(page.startIndex..., in: page))
            DispatchQueue.main.async {
                if let match = match, let range = Range(match.range(at: 1), in: page) { self.token = String(page[range]); done(true) }
                else { done(false) }
            }
        }.resume()
    }
    func call(_ action: String, _ fields: [String:Any] = [:], _ done: @escaping (Result<[String:Any], Error>)->Void) {
        if mock {
            // UI testing never touches Bluetooth, the USB target, or clipboard contents.
            mockCalls.append((action,fields))
            if action == "connect" { mockConnected = true }
            if action == "disconnect" { mockConnected = false }
            if action == "preferences", let value = fields["value"] as? [String:Any] { mockPreferences = value }
            let result: [String:Any] = action == "preferences" ? mockPreferences :
                ["connected":mockConnected,"usb":true,"local_usb":false,"bluetooth":mockConnected,
                 "paused":false,"fault":false,"device":"ui-test","preferences":mockPreferences]
            DispatchQueue.main.asyncAfter(deadline: .now()+(action == "text" ? 0.4 : 0.03)) { done(.success(result)) }; return
        }
        var request = URLRequest(url: URL(string: base + "/api")!)
        request.httpMethod = "POST"; request.timeoutInterval = 100
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.setValue(base, forHTTPHeaderField: "Origin"); request.setValue(token, forHTTPHeaderField: "X-Agent-Token")
        request.httpBody = try? JSONSerialization.data(withJSONObject: fields.merging(["action":action]) { _, new in new })
        session.dataTask(with: request) { data, response, error in
            // Neither request bodies nor arbitrary transport error descriptions are logged.
            let json = (try? JSONSerialization.jsonObject(with: data ?? Data())) as? [String:Any]
            DispatchQueue.main.async {
                if let json = json, (response as? HTTPURLResponse)?.statusCode == 200 { done(.success(json)) }
                else { done(.failure(BridgeFailure(message: json?["error"] as? String ?? "The keyboard service is unavailable. Reopen the app to reconnect."))) }
            }
        }.resume()
    }
}

// Mac hardware key codes → USB HID usages. Standalone modifiers are deliberately
// deferred until a non-modifier key; switching apps must never leak Command to USB.
let hidCodes: [UInt16: UInt8] = [0:4,1:22,2:7,3:9,4:11,5:10,6:29,7:27,8:6,9:25,11:5,12:20,13:26,14:8,15:21,16:28,17:23,
    18:30,19:31,20:32,21:33,22:35,23:34,24:46,25:38,26:36,27:45,28:37,29:39,30:48,31:18,32:24,33:47,34:12,35:19,
    36:40,37:15,38:13,39:52,40:14,41:51,42:49,43:54,44:56,45:17,46:16,47:55,48:43,49:44,50:53,51:42,53:41,
    96:62,97:63,98:64,99:60,100:65,101:66,103:68,109:67,111:69,115:74,116:75,117:76,118:61,119:77,120:59,121:78,122:58,123:80,124:79,125:81,126:82]
func modifiers(_ event: NSEvent) -> Int {
    let f = event.modifierFlags
    return (f.contains(.control) ? 1 : 0) | (f.contains(.shift) ? 2 : 0) | (f.contains(.option) ? 4 : 0) | (f.contains(.command) ? 8 : 0)
}
func shortcutName(_ event: NSEvent) -> String {
    var names: [String] = []
    if event.modifierFlags.contains(.command) { names.append("cmd") }
    if event.modifierFlags.contains(.control) { names.append("ctrl") }
    if event.modifierFlags.contains(.option) { names.append("alt") }
    if event.modifierFlags.contains(.shift) { names.append("shift") }
    names.append(event.keyCode == 48 ? "tab" : event.keyCode == 49 ? "space" : (event.charactersIgnoringModifiers ?? "").lowercased())
    return names.joined(separator: "+")
}
final class WindowSurface: NSView {
    override func draw(_ dirtyRect: NSRect) { NSColor.windowBackgroundColor.setFill(); bounds.fill() }
}
final class CapturePad: NSView {
    weak var owner: App?
    override var acceptsFirstResponder: Bool { true }
    override func mouseDown(with event: NSEvent) { owner?.activate() }
    override func accessibilityPerformPress() -> Bool { owner?.activate(); return true }
    override func keyDown(with event: NSEvent) { owner?.key(event, down: true) }
    override func keyUp(with event: NSEvent) { owner?.key(event, down: false) }
    override func flagsChanged(with event: NSEvent) {} // No standalone modifiers on the target.
    override func performKeyEquivalent(with event: NSEvent) -> Bool {
        guard let owner = owner, owner.active, event.modifierFlags.contains(.command) else { return super.performKeyEquivalent(with: event) }
        if owner.localShortcuts.contains(shortcutName(event)) { return super.performKeyEquivalent(with: event) }
        owner.command(event); return true
    }
    override func draw(_ dirtyRect: NSRect) {
        let active = owner?.active == true
        let surface = NSBezierPath(roundedRect: bounds.insetBy(dx: 1, dy: 1), xRadius: 10, yRadius: 10)
        NSColor.textBackgroundColor.setFill(); surface.fill()
        if active { NSColor.controlAccentColor.withAlphaComponent(0.055).setFill(); surface.fill() }
        (active ? NSColor.controlAccentColor : NSColor.separatorColor).setStroke()
        let border = NSBezierPath(roundedRect: bounds.insetBy(dx: 1, dy: 1), xRadius: 10, yRadius: 10); border.lineWidth = active ? 2 : 1; border.stroke()
        let symbol = NSImage(systemSymbolName: active ? "keyboard.fill" : "keyboard", accessibilityDescription: nil)
        symbol?.draw(in: NSRect(x: bounds.midX-25, y: bounds.midY+28, width: 50, height: 32))
        let title = owner?.padTitle ?? "Connecting…"
        let detail = owner?.padDetail ?? ""
        let style = NSMutableParagraphStyle(); style.alignment = .center
        (title as NSString).draw(in: NSRect(x: 24,y: bounds.midY-10,width: bounds.width-48,height: 26), withAttributes: [.font:NSFont.systemFont(ofSize:20,weight:.medium),.foregroundColor:NSColor.labelColor,.paragraphStyle:style])
        (detail as NSString).draw(in: NSRect(x: 24,y: bounds.midY-56,width: bounds.width-48,height: 40), withAttributes: [.font:NSFont.systemFont(ofSize:13),.foregroundColor:NSColor.secondaryLabelColor,.paragraphStyle:style])
    }
}

final class App: NSObject, NSApplicationDelegate, NSWindowDelegate {
    var window: NSWindow!; var server: Process?; let api = BridgeAPI()
    let pad = CapturePad(); let connectionLabel = NSTextField(labelWithString: "Starting…")
    let status = NSTextField(wrappingLabelWithString: "")
    var connectButton: NSButton!; var pasteButton: NSButton!; var copyButton: NSButton!; var stopButton: NSButton!
    var keyboardButton: NSButton!; var keyboard: NSStackView!; var settingsWindow: NSWindow?; var deviceWindow: NSWindow?
    var shortcutField: NSTextField!; var resumeCheck: NSButton!; var newlineCheck: NSButton!; var targetPopup: NSPopUpButton!
    var devicePopup: NSPopUpButton!; var deviceIDs: [String] = []; var deviceStatus: NSTextField!
    var connected = false, usb = false, localUSB = false, fault = false, connecting = false, polling = false
    var armed = false, active = false, typing = false, wantConnection = true
    var resumeOnFocus = true, allowNewlines = false, targetModifier = "ctrl"
    var localShortcuts: Set<String> = ["cmd+tab","cmd+shift+tab","cmd+space","cmd+q"]
    var timer: Timer?; var retryAt = Date.distantPast
    var epoch = 0, releasing = 0, sticky = 0
    var inFlight = false
    var jobs: [(String,[String:Any],Int,((Bool)->Void)?)] = []
    var held: [UInt16:Int] = [:]
    // A local clipboard generation detects a new Mac copy without reading its text.
    // A copy/cut sent by this app uses target-side paste until that generation changes.
    var remoteCopyGeneration: Int?
    var clipboardGeneration: Int { api.mock ? 0 : NSPasteboard.general.changeCount }
    var keyButtons: [NSButton] = []
    var ready: Bool { connected && usb && !fault }
    var padTitle: String {
        if connecting { return "Connecting to Flipper…" }
        if !connected { return "Flipper is disconnected" }
        if !usb { return "Connect USB to the device you want to control" }
        if localUSB { return "USB is connected to this Mac" }
        if fault { return "Paused on Flipper" }
        if typing { return "Pasting…" }
        if active { return "Your keyboard controls the USB device" }
        return armed ? "Capture paused while you use another app" : "Click here to start typing"
    }
    var padDetail: String {
        if connecting { return "Using your saved pairing. No scan needed." }
        if !connected { return "Keep Agent Remote Keyboard open on the Flipper." }
        if !usb { return "Bluetooth is connected. The USB target is not connected yet." }
        if localUSB { return "Move USB to the TV or another computer to use physical capture." }
        if fault { return "Press OK on the Flipper to resume." }
        return active ? "⌘V pastes your clipboard · ⌘C copies on the target · Esc pauses" : "Switch apps normally. Capture can resume when you return."
    }
    func button(_ title: String, _ action: Selector) -> NSButton {
        let b = NSButton(title:title,target:self,action:action); b.bezelStyle = .rounded; return b
    }
    func stack(_ views: [NSView], vertical: Bool = false) -> NSStackView {
        let s = NSStackView(views: views); s.orientation = vertical ? .vertical : .horizontal; s.spacing = 10; s.alignment = vertical ? .leading : .centerY; return s
    }
    func applicationDidFinishLaunching(_ notification: Notification) {
        window = NSWindow(contentRect:NSRect(x:0,y:0,width:820,height:530),styleMask:[.titled,.closable,.miniaturizable,.resizable],backing:.buffered,defer:false)
        window.title = api.mock ? "Agent Remote Keyboard — UI Test" : "Agent Remote Keyboard"; window.minSize = NSSize(width:720,height:500); window.delegate = self
        let content = WindowSurface(); window.contentView = content
        connectionLabel.font = .systemFont(ofSize:13,weight:.medium)
        connectButton = button("Connect",#selector(toggleConnection)); let devices = button("Devices…",#selector(showDevices)); let prefs = button("Preferences…",#selector(showPreferences))
        let spacer = NSView(); spacer.setContentHuggingPriority(.defaultLow,for:.horizontal)
        let toolbar = stack([connectionLabel,spacer,connectButton,devices,prefs])
        pad.owner = self; pad.setAccessibilityElement(true); pad.setAccessibilityRole(.button); pad.setAccessibilityLabel("Keyboard capture")
        pasteButton = button("Paste  ⌘V",#selector(pasteClipboard)); copyButton = button("Copy on target  ⌘C",#selector(copyTarget)); stopButton = button("Pause  Esc",#selector(pauseCapture))
        keyboardButton = button("Show keyboard",#selector(toggleKeyboard))
        let toolbar2 = stack([pasteButton,copyButton,stopButton,NSView(),keyboardButton])
        keyboard = stack([],vertical:true); keyboard.spacing = 4; keyboard.isHidden = true
        makeKeyboard()
        status.font = .systemFont(ofSize:12); status.textColor = .secondaryLabelColor; status.maximumNumberOfLines = 2; status.heightAnchor.constraint(greaterThanOrEqualToConstant:28).isActive = true
        let root = stack([toolbar,pad,toolbar2,keyboard,status],vertical:true); root.spacing = 16
        content.addSubview(root); root.translatesAutoresizingMaskIntoConstraints = false
        NSLayoutConstraint.activate([root.leadingAnchor.constraint(equalTo:content.leadingAnchor,constant:20),root.trailingAnchor.constraint(equalTo:content.trailingAnchor,constant:-20),root.topAnchor.constraint(equalTo:content.topAnchor,constant:16),root.bottomAnchor.constraint(equalTo:content.bottomAnchor,constant:-16),pad.heightAnchor.constraint(greaterThanOrEqualToConstant:220)])
        for v: NSView in [toolbar,pad,toolbar2,keyboard!,status] { v.widthAnchor.constraint(equalTo:root.widthAnchor).isActive = true }
        pad.setContentHuggingPriority(.defaultLow,for:.vertical)
        setupMenus(); window.center(); window.makeKeyAndOrderFront(nil); NSApp.activate(ignoringOtherApps:true); update()
        if api.mock { bootstrap(attempt:0); if CommandLine.arguments.contains("--self-test") { DispatchQueue.main.asyncAfter(deadline:.now()+1) { self.runUITest() } }; return }
        guard let repo = Bundle.main.object(forInfoDictionaryKey:"AgentRepository") as? String else { message("Repository location is missing.",error:true); return }
        let p = Process(); p.executableURL = URL(fileURLWithPath:repo+"/.venv/bin/python"); p.arguments = [repo+"/desktop/agent_keyboard.py","app","--no-open"]
        p.standardOutput = FileHandle.nullDevice; p.standardError = FileHandle.nullDevice
        do { try p.run(); server = p; bootstrap(attempt:0) } catch { message("Could not start the keyboard service. Reinstall the app from its repository.",error:true) }
    }
    func setupMenus() {
        let menu = NSMenu(); let appItem = NSMenuItem(); menu.addItem(appItem); appItem.submenu = NSMenu()
        appItem.submenu?.addItem(withTitle:"Preferences…",action:#selector(showPreferences),keyEquivalent:",").target = self
        appItem.submenu?.addItem(.separator()); appItem.submenu?.addItem(withTitle:"Quit Agent Remote Keyboard",action:#selector(NSApplication.terminate(_:)),keyEquivalent:"q")
        let edit = NSMenuItem(); edit.submenu = NSMenu(title:"Edit"); menu.addItem(edit)
        for (name,key,selector) in [("Cut","x","cut:"),("Copy","c","copy:"),("Paste","v","paste:"),("Select All","a","selectAll:")] { edit.submenu?.addItem(withTitle:name,action:Selector(selector),keyEquivalent:key) }
        NSApp.mainMenu = menu
    }
    func bootstrap(attempt: Int) {
        api.bootstrap { ok in
            if !ok { if attempt < 40 { DispatchQueue.main.asyncAfter(deadline:.now()+0.2) { self.bootstrap(attempt:attempt+1) } } else { self.message("The keyboard service did not start. Close other copies and reopen the app.",error:true) }; return }
            self.api.call("session") { result in
                switch result {
                case .success(let s):
                    self.loadPreferences(s["preferences"] as? [String:Any] ?? [:]); self.apply(s)
                    if !self.connected { if s["device"] as? String != nil { self.connect() } else { self.wantConnection = false; self.showDevices() } }
                    self.timer = Timer.scheduledTimer(withTimeInterval:3,repeats:true) { [weak self] _ in self?.poll() }
                case .failure(let e): self.message(e.localizedDescription,error:true)
                }
            }
        }
    }
    func loadPreferences(_ s: [String:Any]) {
        if let list = s["local_shortcuts"] as? [String] { localShortcuts = Set(list) }
        resumeOnFocus = s["resume_on_focus"] as? Bool ?? true; allowNewlines = s["allow_newlines"] as? Bool ?? false; targetModifier = s["target_modifier"] as? String ?? "ctrl"
    }
    func apply(_ s: [String:Any]) {
        let wasReady = ready
        connected = s["connected"] as? Bool ?? false; usb = s["usb"] as? Bool ?? false; localUSB = s["local_usb"] as? Bool ?? false
        fault = (s["paused"] as? Bool ?? false) || (s["fault"] as? Bool ?? false)
        if !connected { remoteCopyGeneration = nil }; if wasReady && (!ready || localUSB) { release(disarm:true) }
        update()
    }
    func update() {
        connectionLabel.stringValue = connecting ? "◌ Connecting…" : connected ? (usb ? "● Flipper connected · USB ready" : "● Flipper connected · USB missing") : "○ Disconnected"
        connectionLabel.textColor = connected && usb ? .systemGreen : .secondaryLabelColor
        connectButton.title = connected ? "Disconnect" : "Connect"; connectButton.isEnabled = !connecting
        pasteButton.isEnabled = ready && !typing; copyButton.isEnabled = ready && !typing; stopButton.isEnabled = connected
        keyButtons.forEach { $0.isEnabled = ready && !typing }
        pad.needsDisplay = true; pad.setAccessibilityHelp(padTitle + ". " + padDetail)
    }
    func message(_ text: String, error: Bool = false) { status.stringValue = text; status.textColor = error ? .systemRed : .secondaryLabelColor }
    func connect(_ device: String? = nil) {
        guard !connecting else { return }; connecting = true; wantConnection = true; update(); message("Connecting to your Flipper…")
        api.call("connect",device.map { ["device":$0] } ?? [:]) { result in
            self.connecting = false
            switch result { case .success(let s): self.apply(s); self.message(self.usb ? "Click the capture area to type. No keys are sent until you do." : "Bluetooth is connected. Plug Flipper USB into the target device.")
            case .failure(let e): self.connected = false; self.retryAt = Date().addingTimeInterval(10); self.message(e.localizedDescription,error:true); self.update() }
        }
    }
    @objc func toggleConnection() {
        if connected { wantConnection = false; release(disarm:true); api.call("disconnect") { _ in self.connected = false; self.update(); self.message("Disconnected.") } }
        else { connect() }
    }
    func poll() {
        guard !connecting && !polling && !typing else { return }
        if !connected { if wantConnection && Date() > retryAt { connect() }; return }
        polling = true; api.call("status") { result in
            self.polling = false
            switch result { case .success(let s): self.apply(s)
            case .failure: self.connected = false; self.release(disarm:true); self.retryAt = Date().addingTimeInterval(3); self.update(); self.message("Connection lost. Reconnecting; unsent keys will not be replayed.",error:true) }
        }
    }
    func activate() {
        guard ready && !localUSB && !typing else { return }
        armed = true; active = true; window.makeFirstResponder(pad); update(); message("⌘Tab stays on this Mac. Esc pauses capture.")
    }
    func release(disarm: Bool) {
        epoch += 1; jobs.removeAll(); held.removeAll(); sticky = 0; keyButtons.forEach { $0.state = .off }; if disarm { armed = false }; active = false; typing = false; update()
        guard connected else { return }; releasing += 1
        api.call("release") { result in self.releasing -= 1; if case .failure(let e) = result { self.message(e.localizedDescription,error:true) }; self.pump() }
    }
    @objc func pauseCapture() { release(disarm:true); message("Capture paused. Click the capture area to resume.") }
    func windowDidResignKey(_ notification: Notification) { release(disarm:!resumeOnFocus) }
    func windowDidBecomeKey(_ notification: Notification) { if armed && resumeOnFocus { activate() } }
    func enqueue(_ action: String, _ fields: [String:Any], done: ((Bool)->Void)? = nil) { jobs.append((action,fields,epoch,done)); pump() }
    func pump() {
        guard !inFlight && releasing == 0 && !jobs.isEmpty else { return }
        let job = jobs.removeFirst(); if job.2 != epoch { pump(); return }; inFlight = true
        api.call(job.0,job.1) { result in
            self.inFlight = false
            if job.2 == self.epoch {
                switch result { case .success: job.3?(true)
                case .failure(let e): self.remoteCopyGeneration = nil; self.release(disarm:true); self.message(e.localizedDescription,error:true); job.3?(false) }
            }
            self.pump()
        }
    }
    func key(_ event: NSEvent, down: Bool) {
        guard active else { return }
        if event.keyCode == 53 { if down { pauseCapture() }; return }
        guard !typing else { return }
        if localShortcuts.contains(shortcutName(event)) { return }
        if event.modifierFlags.contains(.command) { if down { command(event) }; return }
        guard let code = hidCodes[event.keyCode] else { return }
        if down { if event.isARepeat || held[event.keyCode] != nil { return }; held[event.keyCode] = modifiers(event) }
        guard let mods = held[event.keyCode] else { return }
        if !down { held.removeValue(forKey:event.keyCode) }
        enqueue("key",["key":Int(code),"mods":mods,"down":down])
    }
    func command(_ event: NSEvent) {
        guard active && !typing && !event.isARepeat && !localShortcuts.contains(shortcutName(event)) else { return }
        if event.keyCode == 9 {
            if event.modifierFlags.contains(.option) { pasteMacClipboard() } else { pasteClipboard() }
            return
        }
        if event.keyCode == 8 { copyTarget(); return }
        if event.keyCode == 7 { remoteCopyGeneration = clipboardGeneration }
        let names: [UInt16:String] = [8:"c",7:"x",0:"a",6:"z",16:"y"]
        if let key = names[event.keyCode] { enqueue("tap",["chord":targetModifier+(event.modifierFlags.contains(.shift) ? "+shift" : "")+"+"+key]); return }
        if let code = hidCodes[event.keyCode] {
            enqueue("key",["key":Int(code),"mods":modifiers(event),"down":true]); enqueue("key",["key":Int(code),"mods":modifiers(event),"down":false])
        }
    }
    @objc func copyTarget() {
        guard ready && !typing else { return }
        remoteCopyGeneration = clipboardGeneration
        enqueue("tap",["chord":targetModifier+"+c"])
        message("Copied on the target. ⌘V pastes there; a new copy on the Mac switches back.")
    }
    @objc func pasteClipboard() {
        guard ready && !typing else { return }
        if remoteCopyGeneration == clipboardGeneration {
            enqueue("tap",["chord":targetModifier+"+v"])
            message("Paste sent to the target clipboard.")
        } else { pasteMacClipboard() }
    }
    func pasteMacClipboard() {
        guard ready && !typing else { return }
        remoteCopyGeneration = nil
        let text = api.mock ? "UI test sample" : NSPasteboard.general.string(forType:.string) ?? ""
        guard !text.isEmpty else { message("The clipboard has no text."); return }
        guard text.count <= 8192 else { message("Paste is limited to 8192 characters at a time.",error:true); return }
        typing = true; held.removeAll(); update(); message("Pasting… Esc or Pause stops without retrying.")
        enqueue("release",[:]); enqueue("text",["text":text,"multiline":allowNewlines]) { success in
            self.typing = false; self.update(); if success { self.message("Pasted. No Enter was added.") }
        }
    }
    @objc func toggleKeyboard() { keyboard.isHidden.toggle(); keyboardButton.title = keyboard.isHidden ? "Show keyboard" : "Hide keyboard"; if !keyboard.isHidden && window.frame.height < 710 { window.setContentSize(NSSize(width:window.contentView!.frame.width,height:710)) } }
    func makeKeyboard() {
        let rows = [["Esc","F1","F2","F3","F4","F5","F6","F7","F8","F9","F10","F11","F12"],
                    ["`","1","2","3","4","5","6","7","8","9","0","-","=","Backspace"],
                    ["Tab","q","w","e","r","t","y","u","i","o","p","[","]","\\"],
                    ["a","s","d","f","g","h","j","k","l",";","'","Enter"],
                    ["Shift","z","x","c","v","b","n","m",",",".","/","↑"],
                    ["Ctrl","Alt","Cmd","Space","←","↓","→","Delete"]]
        for row in rows {
            let buttons = row.map { name -> NSButton in let b = button(["Backspace":"⌫","Enter":"↩" ][name] ?? name,#selector(screenKey(_:))); b.identifier = NSUserInterfaceItemIdentifier(name); if ["Shift","Ctrl","Alt","Cmd"].contains(name) { b.setButtonType(.pushOnPushOff) }; keyButtons.append(b); return b }
            let line = stack(buttons); line.spacing = 4; line.distribution = .fillEqually; keyboard.addArrangedSubview(line); line.widthAnchor.constraint(equalTo:keyboard.widthAnchor).isActive = true
        }
    }
    @objc func screenKey(_ sender: NSButton) {
        guard ready && !typing else { return }; let name = sender.identifier!.rawValue
        let bits = ["Ctrl":1,"Shift":2,"Alt":4,"Cmd":8]
        if let bit = bits[name] { sticky ^= bit; sender.state = sticky & bit == 0 ? .off : .on; return }
        let alias = ["Esc":"escape","←":"left","↓":"down","↑":"up","→":"right",",":"comma",".":"period","/":"slash","`":"backquote","-":"minus","=":"equal","[":"leftbracket","]":"rightbracket","\\":"backslash",";":"semicolon","\'":"quote"]
        let prefix = [("ctrl",1),("shift",2),("alt",4),("cmd",8)].filter { sticky & $0.1 != 0 }.map { $0.0 }
        enqueue("tap",["chord":(prefix+[alias[name] ?? name.lowercased()]).joined(separator:"+")])
    }
    @objc func showPreferences() {
        release(disarm:true)
        if let existing = settingsWindow { existing.makeKeyAndOrderFront(nil); return }
        let panel = NSWindow(contentRect:NSRect(x:0,y:0,width:530,height:340),styleMask:[.titled,.closable],backing:.buffered,defer:false); panel.title = "Keyboard Preferences"; panel.isReleasedWhenClosed = false; settingsWindow = panel
        let heading = NSTextField(labelWithString:"Keep these shortcuts on this Mac"); heading.font = .systemFont(ofSize:13,weight:.medium)
        shortcutField = NSTextField(string:localShortcuts.sorted().joined(separator:", ")); shortcutField.placeholderString = "cmd+tab, cmd+shift+tab, cmd+space, cmd+q"
        let help = NSTextField(wrappingLabelWithString:"Comma-separated shortcuts. macOS may reserve system shortcuts even when removed. ⌥⌘V always pastes from the Mac clipboard."); help.textColor = .secondaryLabelColor; help.font = .systemFont(ofSize:11)
        resumeCheck = NSButton(checkboxWithTitle:"Resume capture when I return to this app",target:nil,action:nil); resumeCheck.state = resumeOnFocus ? .on : .off
        newlineCheck = NSButton(checkboxWithTitle:"Allow pasted text to press Enter and Tab",target:nil,action:nil); newlineCheck.state = allowNewlines ? .on : .off
        targetPopup = NSPopUpButton(); targetPopup.addItems(withTitles:["Control — TV, Windows, Linux","Command — Mac"]); targetPopup.selectItem(at:targetModifier == "cmd" ? 1 : 0)
        let editHelp = NSTextField(labelWithString:"⌘C / ⌘X / ⌘A / ⌘Z use this modifier on the target:"); editHelp.font = .systemFont(ofSize:12)
        let save = button("Save",#selector(savePreferences)); save.keyEquivalent = "\r"
        let form = stack([heading,shortcutField,help,resumeCheck,newlineCheck,editHelp,targetPopup,save],vertical:true)
        panel.contentView = padded(form,size:NSSize(width:530,height:340)); panel.center(); panel.makeKeyAndOrderFront(nil)
    }
    func padded(_ form: NSStackView, size: NSSize) -> NSView {
        let view = WindowSurface(frame:NSRect(origin:.zero,size:size)); view.addSubview(form); form.translatesAutoresizingMaskIntoConstraints = false
        NSLayoutConstraint.activate([form.leadingAnchor.constraint(equalTo:view.leadingAnchor,constant:20),form.trailingAnchor.constraint(equalTo:view.trailingAnchor,constant:-20),form.topAnchor.constraint(equalTo:view.topAnchor,constant:20)])
        for v in form.arrangedSubviews where v is NSTextField { v.widthAnchor.constraint(equalTo:form.widthAnchor).isActive = true }; return view
    }
    @objc func savePreferences() {
        let list = shortcutField.stringValue.split(separator:",").map { $0.trimmingCharacters(in:.whitespaces).lowercased() }.filter { !$0.isEmpty }
        let value: [String:Any] = ["local_shortcuts":list,"resume_on_focus":resumeCheck.state == .on,"allow_newlines":newlineCheck.state == .on,"target_modifier":targetPopup.indexOfSelectedItem == 1 ? "cmd" : "ctrl"]
        api.call("preferences",["value":value]) { result in
            switch result { case .success(let s): self.loadPreferences(s); self.settingsWindow?.close(); self.settingsWindow = nil; self.message("Preferences saved.")
            case .failure(let e): let alert = NSAlert(); alert.messageText = "Could not save preferences"; alert.informativeText = e.localizedDescription; alert.beginSheetModal(for:self.settingsWindow!) }
        }
    }
    @objc func showDevices() {
        release(disarm:true)
        if let existing = deviceWindow { existing.makeKeyAndOrderFront(nil); return }
        let panel = NSWindow(contentRect:NSRect(x:0,y:0,width:460,height:180),styleMask:[.titled,.closable],backing:.buffered,defer:false); panel.title = "Choose Flipper"; panel.isReleasedWhenClosed = false; deviceWindow = panel
        devicePopup = NSPopUpButton(); devicePopup.addItem(withTitle:"Saved Flipper"); deviceIDs = [""]
        deviceStatus = NSTextField(wrappingLabelWithString:"Your saved Flipper reconnects automatically. Scan only to choose a different device."); deviceStatus.font = .systemFont(ofSize:12); deviceStatus.textColor = .secondaryLabelColor
        let controls = stack([button("Scan nearby",#selector(scanDevices)),button("Connect",#selector(connectSelected))])
        panel.contentView = padded(stack([deviceStatus,devicePopup,controls],vertical:true),size:NSSize(width:460,height:180)); panel.center(); panel.makeKeyAndOrderFront(nil)
    }
    @objc func scanDevices() {
        if api.mock { deviceStatus.stringValue = "Saved Flipper is available."; return }
        deviceStatus.stringValue = "Looking for nearby Flippers…"
        // The scan endpoint returns an array, so use a small dedicated request.
        var request = URLRequest(url:URL(string:api.base+"/api")!); request.httpMethod = "POST"; request.setValue(api.base,forHTTPHeaderField:"Origin"); request.setValue(api.token,forHTTPHeaderField:"X-Agent-Token"); request.setValue("application/json",forHTTPHeaderField:"Content-Type"); request.httpBody = Data("{\"action\":\"scan\"}".utf8)
        api.session.dataTask(with:request) { data,_,_ in
            let devices = (try? JSONSerialization.jsonObject(with:data ?? Data())) as? [[String:Any]]
            DispatchQueue.main.async {
                guard let devices = devices else { self.deviceStatus.stringValue = "Could not scan. Try connecting to the saved Flipper."; return }
                self.devicePopup.removeAllItems(); self.devicePopup.addItem(withTitle:"Saved Flipper"); self.deviceIDs = [""]
                for d in devices { if let id = d["device"] as? String { self.deviceIDs.append(id); self.devicePopup.addItem(withTitle:d["name"] as? String ?? "Flipper") } }
                self.deviceStatus.stringValue = "Choose a Flipper and connect. A missing scan result does not remove your saved pairing."
            }
        }.resume()
    }
    @objc func connectSelected() { let i = devicePopup.indexOfSelectedItem; let id = deviceIDs.indices.contains(i) ? deviceIDs[i] : ""; deviceWindow?.close(); deviceWindow = nil; connect(id.isEmpty ? nil : id) }

    func runUITest() {
        func check(_ ok: Bool, _ name: String) { if !ok { print("FAIL " + name); fflush(stdout); exit(1) } }
        func event(_ code: UInt16, _ chars: String, _ mods: NSEvent.ModifierFlags = [], _ type: NSEvent.EventType = .keyDown) -> NSEvent {
            NSEvent.keyEvent(with:type,location:.zero,modifierFlags:mods,timestamp:0,windowNumber:window.windowNumber,context:nil,characters:chars,charactersIgnoringModifiers:chars,isARepeat:false,keyCode:code)!
        }
        check(connected && ready,"automatic saved connection")
        activate(); check(active,"capture starts")
        let before = api.mockCalls.count
        _ = pad.performKeyEquivalent(with:event(48,"\t",.command))
        check(api.mockCalls.count == before,"Command-Tab excluded")
        pad.flagsChanged(with:event(55,"",.command,.flagsChanged))
        check(api.mockCalls.count == before,"standalone Command never forwarded")
        _ = window.performKeyEquivalent(with:event(8,"c",.command))
        DispatchQueue.main.asyncAfter(deadline:.now()+0.15) {
            check(self.api.mockCalls.contains { $0.0 == "tap" && $0.1["chord"] as? String == "ctrl+c" },"native Command-C routes to target")
            _ = self.window.performKeyEquivalent(with:event(9,"v",.command))
            DispatchQueue.main.asyncAfter(deadline:.now()+0.1) {
                check(self.api.mockCalls.contains { $0.0 == "tap" && $0.1["chord"] as? String == "ctrl+v" },"copy then paste stays on target")
                self.remoteCopyGeneration = -1 // A new local clipboard generation.
                _ = self.window.performKeyEquivalent(with:event(9,"v",.command))
            }
            DispatchQueue.main.asyncAfter(deadline:.now()+0.3) {
                check(self.api.mockCalls.contains { $0.0 == "text" && $0.1["text"] as? String == "UI test sample" },"native Command-V pastes inline")
                self.pad.keyDown(with:event(53,"\u{1b}"))
                check(!self.armed && !self.typing,"Escape stops an in-flight paste")
                DispatchQueue.main.asyncAfter(deadline:.now()+0.5) {
                    self.activate(); self.windowDidResignKey(Notification(name:NSWindow.didResignKeyNotification))
                    check(self.armed && !self.active,"app switch suspends without disarming")
                    self.windowDidBecomeKey(Notification(name:NSWindow.didBecomeKeyNotification))
                    check(self.active,"return resumes capture")
                    self.pauseCapture(); self.windowDidBecomeKey(Notification(name:NSWindow.didBecomeKeyNotification))
                    check(!self.active,"explicit pause does not resume")
                    self.apply(["connected":true,"usb":false,"local_usb":false]); self.activate()
                    check(!self.active && self.padTitle.contains("Connect USB"),"missing USB does not claim readiness")
                    self.apply(["connected":true,"usb":true,"local_usb":true]); self.activate()
                    check(!self.active,"same-Mac capture remains blocked")
                    self.apply(["connected":true,"usb":true,"local_usb":false])
                    self.showPreferences(); self.shortcutField.stringValue = "cmd+tab, cmd+shift+tab"; self.savePreferences()
                    DispatchQueue.main.asyncAfter(deadline:.now()+0.1) {
                        check(self.localShortcuts == Set(["cmd+tab","cmd+shift+tab"]),"local shortcut configuration")
                        self.activate(); self.message("Ready. ⌘Tab stays on this Mac; ⌘V pastes directly.")
                        self.window.contentView?.layoutSubtreeIfNeeded()
                        if let view = self.window.contentView, let rep = view.bitmapImageRepForCachingDisplay(in:view.bounds) {
                            view.cacheDisplay(in:view.bounds,to:rep)
                            if let data = rep.representation(using:.png,properties:[:]), let at = CommandLine.arguments.firstIndex(of:"--snapshot"), at+1 < CommandLine.arguments.count { try? data.write(to:URL(fileURLWithPath:CommandLine.arguments[at+1])) }
                        }
                        print("PASS native auto-connect, capture, Cmd-Tab exclusion, Cmd-C/Cmd-V clipboard routing, Escape during paste, focus resume, preferences"); fflush(stdout); NSApp.terminate(nil)
                    }
                }
            }
        }
    }
    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }
    func applicationWillTerminate(_ notification: Notification) { timer?.invalidate(); server?.terminate() }
}
let application = NSApplication.shared
let delegate = App(); application.delegate = delegate; application.setActivationPolicy(.regular); application.run()
