import AppKit
import SwiftUI
import WebKit
import ServiceManagement
import Carbon

@MainActor final class Controller: NSObject, ObservableObject, NSApplicationDelegate, NSWindowDelegate {
    @Published var values: [String: JSONValue]
    @Published var manageSpeech: Bool
    @Published var assistantStatus = "Starting assistant…"
    @Published var voiceStatus = "Voice off"
    @Published var message = ""
    @Published var ready = false
    @Published var busy = false
    @Published var selection: String? = "Mac and startup"
    @Published var loginEnabled = false
    @Published var windowChrome = WindowChromeState()
    @Published var chromeTopInset: CGFloat = 0
    let fields: [SettingField]
    let runtime: Runtime
    let store: ConfigurationStore
    let focus = FocusController()
    private var preferences: Preferences
    private var instanceLock: InstanceLock?
    private var window: NSWindow?
    private var settingsWindow: NSWindow?
    private var statusItem: NSStatusItem?
    private var backend: OwnedService?
    private var speech: OwnedService?
    private var generation = UUID()
    private var backendAttempt = UUID()
    private var speechAttempt = UUID()
    private let stopCoordinator = StopCoordinator()
    private var retryCounts: [String: Int] = [:]
    private var quitting = false
    private var pendingImport = false
    private var mainBrowser: WKWebView?
    private var settingsBrowser: WKWebView?
    private var browserDelegates: [BrowserDelegate] = []
    private var firstRun: Bool
    private var activeBackendToken: String?
    private var pendingPath: String?
    private var writeHotKey: EventHotKeyRef?

    init(resources: URL, support: URL) throws {
        runtime = Runtime(resources: resources, support: support)
        fields = try JSONDecoder().decode([SettingField].self, from: Data(contentsOf: resources.appendingPathComponent("settings-schema.json")))
        store = ConfigurationStore(root: support, vault: KeychainVault(account: support.path),
                                   secretNames: Set(fields.filter(\.secret).map(\.id)))
        firstRun = !FileManager.default.fileExists(atPath: support.appendingPathComponent("settings.json").path)
        preferences = try store.load()
        values = preferences.settings
        manageSpeech = preferences.manageSpeech
        super.init()
        instanceLock = try InstanceLock(path: support.appendingPathComponent("controller.lock"))
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        installMenus()
        focus.setup(root: runtime.support)
        focus.backendProvider = { [weak self] in
            guard let self, self.ready, let token = self.activeBackendToken else { return nil }
            return FocusBackend(origin: URL(string: "http://127.0.0.1:\(self.activePort)")!, instance: token,
                                dataFolder: self.preferences.settings["data_dir"]?.text ?? "")
        }
        focus.openAssistant = { [weak self] in self?.openAssistant() }
        registerWriteHotKey()
        focus.statusChanged = { [weak self] text in
            self?.statusItem?.length = NSStatusItem.variableLength
            self?.statusItem?.button?.title = text.isEmpty ? "" : " " + text
        }
        DistributedNotificationCenter.default().addObserver(self, selector: #selector(openAssistant), name: .init("com.personal-assistant.desktop.open"), object: runtime.support.path)
        loginEnabled = SMAppService.mainApp.status == .enabled
        let event = NSAppleEventManager.shared().currentAppleEvent
        let login = event?.paramDescriptor(forKeyword: keyAEPropData)?.enumCodeValue == keyAELaunchedAsLogInItem
        if !login && !CommandLine.arguments.contains("--background") { openAssistant() }
        Task { await restart(); if firstRun && !login { showSettings() } }
    }

    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        openAssistant(); return true
    }
    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { false }
    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        if quitting { return .terminateNow }
        quitting = true
        focus.shutdown()
        generation = UUID()
        Task { await stopServices(); NSApplication.shared.reply(toApplicationShouldTerminate: true) }
        return .terminateLater
    }

    private func installMenus() {
        let menu = NSMenu(), appMenu = NSMenu()
        appMenu.addItem(withTitle: "About Personal Assistant", action: #selector(NSApplication.orderFrontStandardAboutPanel(_:)), keyEquivalent: "")
        appMenu.addItem(.separator())
        let focusItem = appMenu.addItem(withTitle: "Focus session…", action: #selector(openFocus), keyEquivalent: "f")
        focusItem.keyEquivalentModifierMask = [.command, .shift]; focusItem.target = self
        appMenu.addItem(.separator())
        let settings = appMenu.addItem(withTitle: "Settings…", action: #selector(openSettingsMenu), keyEquivalent: ",")
        settings.target = self
        appMenu.addItem(.separator())
        appMenu.addItem(withTitle: "Hide Personal Assistant", action: #selector(NSApplication.hide(_:)), keyEquivalent: "h")
        appMenu.addItem(withTitle: "Quit Personal Assistant", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        let appItem = NSMenuItem(); appItem.submenu = appMenu; menu.addItem(appItem)
        let edit = NSMenu(title: "Edit")
        for (title, selector, key) in [("Undo", "undo:", "z"), ("Cut", "cut:", "x"), ("Copy", "copy:", "c"), ("Paste", "paste:", "v"), ("Select All", "selectAll:", "a")] {
            edit.addItem(withTitle: title, action: Selector(selector), keyEquivalent: key)
        }
        let editItem = NSMenuItem(title: "Edit", action: nil, keyEquivalent: ""); editItem.submenu = edit; menu.addItem(editItem)
        let viewMenu = NSMenu(title: "View")
        let exitReading = viewMenu.addItem(withTitle: "Exit Reading Focus", action: #selector(exitReadingFocus), keyEquivalent: "e")
        exitReading.keyEquivalentModifierMask = [.command, .shift]; exitReading.target = self
        let fullScreen = viewMenu.addItem(withTitle: "Toggle Full Screen", action: #selector(toggleMainFullScreen), keyEquivalent: "f")
        fullScreen.keyEquivalentModifierMask = [.command, .control]; fullScreen.target = self
        let viewItem = NSMenuItem(title: "View", action: nil, keyEquivalent: ""); viewItem.submenu = viewMenu; menu.addItem(viewItem)
        let windows = NSMenu(title: "Window")
        windows.addItem(withTitle: "Minimize", action: #selector(NSWindow.performMiniaturize(_:)), keyEquivalent: "m")
        windows.addItem(withTitle: "Close", action: #selector(NSWindow.performClose(_:)), keyEquivalent: "w")
        let windowItem = NSMenuItem(title: "Window", action: nil, keyEquivalent: ""); windowItem.submenu = windows; menu.addItem(windowItem)
        NSApp.mainMenu = menu
        NSApp.windowsMenu = windows
        statusItem = NSStatusBar.system.statusItem(withLength: NSStatusItem.squareLength)
        statusItem?.button?.image = NSImage(systemSymbolName: "book.closed", accessibilityDescription: "Personal Assistant")
        let tray = NSMenu()
        for (title, selector) in [("Open Personal Assistant", #selector(openAssistant)), ("Write a letter (⌃⌥W)", #selector(openWrite)), ("Settings…", #selector(openSettingsMenu)), ("Restart services", #selector(restartMenu)), ("Open logs", #selector(openLogs))] {
            let item = tray.addItem(withTitle: title, action: selector, keyEquivalent: ""); item.target = self
        }
        if let checkout = runtime.checkout {
            let note = tray.addItem(withTitle: "Development mode: \(checkout.path)", action: nil, keyEquivalent: ""); note.isEnabled = false
        }
        tray.addItem(.separator())
        for (title, selector) in [("Focus session…", #selector(openFocus)), ("Take a 5-minute break", #selector(breakFocus)), ("Resume focus", #selector(resumeFocus)), ("Emergency stop focus", #selector(endFocus))] {
            let item = tray.addItem(withTitle: title, action: selector, keyEquivalent: ""); item.target = self
        }
        tray.addItem(.separator())
        tray.addItem(withTitle: "Quit Personal Assistant", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        statusItem?.menu = tray
    }

    @objc func openAssistant() {
        if window == nil {
            let w = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1240, height: 820), styleMask: [.titled, .closable, .miniaturizable, .resizable], backing: .buffered, defer: false)
            w.title = "Personal Assistant"; w.minSize = NSSize(width: 800, height: 560)
            w.isReleasedWhenClosed = false; w.delegate = self; w.center()
            w.collectionBehavior.insert(.fullScreenPrimary)
            w.setFrameAutosaveName("AssistantMain")
            w.contentView = NSHostingView(rootView: MainView(controller: self))
            window = w
            updateWindowChrome()
        }
        NSApp.setActivationPolicy(.regular)
        window?.makeKeyAndOrderFront(nil); NSApp.activate(ignoringOtherApps: true)
    }
    @objc func openSettingsMenu() { showSettings() }

    /// Control-Option-W from anywhere on the Mac opens the Write page.
    private func registerWriteHotKey() {
        var spec = EventTypeSpec(eventClass: OSType(kEventClassKeyboard), eventKind: UInt32(kEventHotKeyPressed))
        let me = Unmanaged.passUnretained(self).toOpaque()
        InstallEventHandler(GetApplicationEventTarget(), { _, _, data in
            guard let data else { return noErr }
            let controller = Unmanaged<Controller>.fromOpaque(data).takeUnretainedValue()
            Task { @MainActor in controller.openWrite() }
            return noErr
        }, 1, &spec, me, nil)
        let id = EventHotKeyID(signature: OSType(0x4C455454), id: 1) // "LETT"
        RegisterEventHotKey(UInt32(kVK_ANSI_W), UInt32(controlKey | optionKey), id, GetApplicationEventTarget(), 0, &writeHotKey)
    }
    @objc func openWrite() { openPath("/write") }
    func openPath(_ path: String) {
        openAssistant()
        if let view = mainBrowser, !view.isLoading {
            let literal = String(data: try! JSONEncoder().encode(path), encoding: .utf8)!
            view.evaluateJavaScript("window.dispatchEvent(new CustomEvent('assistant:open-path',{detail:\(literal)}))", completionHandler: nil)
        } else if let view = mainBrowser {
            view.load(URLRequest(url: URL(string: "http://127.0.0.1:\(activePort)\(path)")!))
        } else {
            pendingPath = path
        }
    }
    @objc func toggleMainFullScreen() { openAssistant(); window?.toggleFullScreen(nil) }
    @objc func exitReadingFocus() {
        mainBrowser?.evaluateJavaScript("window.dispatchEvent(new Event('assistant:exit-reading-focus'))", completionHandler: nil)
        setReadingFocus(false)
    }
    func setReadingFocus(_ focused: Bool) {
        guard windowChrome.readingFocus != focused else { return }
        windowChrome.readingFocus = focused
        updateWindowChrome()
    }
    private func updateWindowChrome() {
        guard let window else { return }
        windowChrome.apply(to: window)
        (window.contentView as? NSHostingView<MainView>)?.safeAreaRegions = windowChrome.immersive ? [] : .all
        chromeTopInset = windowChrome.immersive ? WindowChromeState.topObstruction(in: window) : 0
    }
    func windowWillEnterFullScreen(_ notification: Notification) {
        guard notification.object as? NSWindow === window else { return }
        windowChrome.fullScreen = true; updateWindowChrome()
    }
    func windowDidEnterFullScreen(_ notification: Notification) { updateWindowChrome() }
    func windowDidExitFullScreen(_ notification: Notification) {
        guard notification.object as? NSWindow === window else { return }
        windowChrome.fullScreen = false; updateWindowChrome()
    }
    func windowDidFailToEnterFullScreen(_ window: NSWindow) {
        windowChrome.fullScreen = false; updateWindowChrome()
    }
    func windowDidFailToExitFullScreen(_ window: NSWindow) {
        windowChrome.fullScreen = true; updateWindowChrome()
    }
    func windowDidChangeScreen(_ notification: Notification) { updateWindowChrome() }
    func windowDidMove(_ notification: Notification) { updateWindowChrome() }
    func windowDidResize(_ notification: Notification) { updateWindowChrome() }
    @objc func openFocus() { focus.showWindow() }
    @objc func breakFocus() { focus.takeBreak() }
    @objc func resumeFocus() { focus.resume() }
    @objc func endFocus() { focus.end() }
    @objc func restartMenu() { Task { retryCounts = [:]; await restart() } }
    @objc func openLogs() {
        let logs = runtime.support.appendingPathComponent("Logs")
        try? FileManager.default.createDirectory(at: logs, withIntermediateDirectories: true)
        NSWorkspace.shared.open(logs)
    }
    func showSettings(section: String? = nil) {
        if let section { selection = section }
        if settingsWindow == nil {
            let w = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1060, height: 780), styleMask: [.titled, .closable, .miniaturizable, .resizable], backing: .buffered, defer: false)
            w.title = "Assistant Settings"; w.minSize = NSSize(width: 820, height: 600)
            w.isReleasedWhenClosed = false; w.center()
            w.setFrameAutosaveName("AssistantSettings")
            w.contentView = NSHostingView(rootView: SettingsView(controller: self))
            settingsWindow = w
        }
        NSApp.setActivationPolicy(.regular)
        settingsWindow?.makeKeyAndOrderFront(nil); NSApp.activate(ignoringOtherApps: true)
    }

    func browser(settings: Bool) -> WKWebView {
        if let existing = settings ? settingsBrowser : mainBrowser { return existing }
        let configuration = WKWebViewConfiguration()
        configuration.preferences.javaScriptCanOpenWindowsAutomatically = true
        let run = generation
        let delegate = BrowserDelegate(port: activePort, openSettings: settings ? nil : { [weak self] in self?.showSettings(section: "Assistant settings") }, onReadingFocus: settings ? nil : { [weak self] focused in
            guard let self, self.generation == run, self.ready else { return }
            self.setReadingFocus(focused)
        }, onFailure: { [weak self] message in
            if !settings { self?.setReadingFocus(false) }
            self?.assistantStatus = "Could not open the interface: \(message)"
            self?.ready = false
        })
        if !settings {
            configuration.userContentController.add(delegate, name: "openSettings")
            configuration.userContentController.add(delegate, name: "readingFocus")
            configuration.userContentController.addUserScript(WKUserScript(source: "document.addEventListener('click',function(e){var a=e.target.closest&&e.target.closest('a');if(a&&new URL(a.href,location.href).origin===location.origin&&new URL(a.href,location.href).pathname==='/settings'){e.preventDefault();e.stopImmediatePropagation();window.webkit.messageHandlers.openSettings.postMessage(null);}},true);", injectionTime: .atDocumentStart, forMainFrameOnly: true))
        }
        let view = WKWebView(frame: .zero, configuration: configuration)
        view.navigationDelegate = delegate; view.uiDelegate = delegate
        view.allowsBackForwardNavigationGestures = true
        browserDelegates.append(delegate)
        let start = settings ? "/settings" : (pendingPath ?? "/")
        if !settings { pendingPath = nil }
        view.load(URLRequest(url: URL(string: "http://127.0.0.1:\(activePort)\(start)")!))
        if settings { settingsBrowser = view } else { mainBrowser = view }
        return view
    }
    var activePort: Int { Int(preferences.settings["port"]?.text ?? "8000") ?? 8000 }

    private func stopServices() async {
        await stopCoordinator.run { [self] in
            let oldBackend = backend, oldSpeech = speech
            backend = nil; speech = nil
            async let b: Void = oldBackend?.stop() ?? ()
            async let s: Void = oldSpeech?.stop() ?? ()
            _ = await (b, s)
        }
    }
    func restart() async {
        setReadingFocus(false)
        focus.backendWillChange()
        let run = UUID(); generation = run
        activeBackendToken = nil
        ready = false; assistantStatus = "Starting assistant…"; voiceStatus = "Voice off"
        await stopServices()
        guard generation == run && !quitting else { return }
        do {
            let input = try JSONEncoder().encode(preferences.settings)
            let result = try await runtime.tool("validate", input: input)
            guard generation == run && !quitting else { return }
            let normalized = try JSONDecoder().decode([String: JSONValue].self, from: result)
            preferences.settings = normalized
            if !pendingImport { values = normalized }
            try await startBackend(run: run)
            if generation == run { await startSpeech(run: run) }
        } catch {
            if generation == run { assistantStatus = error.localizedDescription }
        }
    }

    private func payload(_ settings: [String: JSONValue], token: String) throws -> Data {
        try JSONEncoder().encode(JSONValue.object(["settings": .object(settings), "token": .string(token), "resources": .string(runtime.appRoot.path)]))
    }
    private func startBackend(run: UUID) async throws {
        guard generation == run && !quitting else { return }
        guard portIsFree(activePort) else { throw AppError.message("Port \(activePort) is already in use. Stop the other assistant or choose another port in Settings → Advanced.") }
        let token = UUID().uuidString
        let attempt = UUID(); backendAttempt = attempt
        backend = try OwnedService(runtime: runtime, kind: "backend", payload: payload(preferences.settings, token: token)) { [weak self] status in
            Task { @MainActor in self?.serviceExited("backend", status: status, run: run, attempt: attempt) }
        }
        assistantStatus = "Preparing your library…"
        let loaded = await waitForService(port: activePort, token: token, run: run, seconds: 60) { self.backendAttempt == attempt }
        guard generation == run && backendAttempt == attempt else { return }
        guard loaded else { throw AppError.message("Assistant could not start. Open logs for details, or check your data folder and port in Settings.") }
        ready = true; assistantStatus = "Assistant ready"
        activeBackendToken = token
        mainBrowser = nil; settingsBrowser = nil
        browserDelegates.removeAll()
        objectWillChange.send()
    }
    private func startSpeech(run: UUID) async {
        guard generation == run, preferences.settings["speech"] == .string("local") else { voiceStatus = "Voice off"; return }
        guard preferences.manageSpeech else { voiceStatus = "External voice server"; return }
        do {
            let port = try managedSpeechPort(preferences.settings)
            guard portIsFree(port) else { throw AppError.message("Voice port \(port) is in use. Stop that server, or turn off Manage local voice in Settings.") }
            voiceStatus = "Starting local voice…"
            let token = UUID().uuidString
            let attempt = UUID(); speechAttempt = attempt
            let data = try JSONEncoder().encode(JSONValue.object(["port": .number(Double(port)), "token": .string(token)]))
            speech = try OwnedService(runtime: runtime, kind: "speech", payload: data) { [weak self] status in
                Task { @MainActor in self?.serviceExited("speech", status: status, run: run, attempt: attempt) }
            }
            let loaded = await waitForService(port: port, token: token, run: run, seconds: 90) { self.speechAttempt == attempt }
            guard generation == run && speechAttempt == attempt else { return }
            voiceStatus = loaded ? "Voice server ready" : "Voice could not start — open logs"
        } catch { voiceStatus = error.localizedDescription }
    }
    private func managedSpeechPort(_ settings: [String: JSONValue]) throws -> Int {
        guard let url = URL(string: settings["speech_url"]?.text ?? ""),
              url.scheme == "http", ["127.0.0.1", "localhost"].contains(url.host ?? ""),
              let port = url.port, (1...65535).contains(port), port != (Int(settings["port"]?.text ?? "8000") ?? 8000),
              ["/v1", "/v1/"].contains(url.path) else {
            throw AppError.message("Managed voice needs http://127.0.0.1:8880/v1 (or another free port). Turn off Manage local voice to use an external server.")
        }
        return port
    }
    private func waitForService(port: Int, token: String, run: UUID, seconds: Int, current: () -> Bool) async -> Bool {
        let end = Date().addingTimeInterval(TimeInterval(seconds))
        let session = URLSession(configuration: .ephemeral)
        defer { session.invalidateAndCancel() }
        while Date() < end && generation == run && !quitting && current() {
            var request = URLRequest(url: URL(string: "http://127.0.0.1:\(port)/desktop-ready")!)
            request.timeoutInterval = 1; request.cachePolicy = .reloadIgnoringLocalCacheData
            if let (data, response) = try? await session.data(for: request),
               (response as? HTTPURLResponse)?.statusCode == 200,
               let result = try? JSONDecoder().decode([String: String].self, from: data), result["instance"] == token { return true }
            try? await Task.sleep(nanoseconds: 400_000_000)
        }
        return false
    }
    private func serviceExited(_ kind: String, status: Int32, run: UUID, attempt: UUID) {
        guard generation == run && !quitting else { return }
        if kind == "backend" {
            guard backendAttempt == attempt else { return }
            backendAttempt = UUID()
            ready = false
            activeBackendToken = nil
            focus.backendWillChange()
            if status == 78 { // INCOMPATIBLE_SCHEMA_EXIT_STATUS in assistant.desktop
                assistantStatus = "This Mac build can’t open the selected library’s database format. Update Personal Assistant or reopen the version that last used this library."
                return
            }
        } else {
            guard speechAttempt == attempt else { return }
            speechAttempt = UUID()
        }
        let count = retryCounts[kind, default: 0]
        if kind == "backend" { assistantStatus = "Assistant stopped. \(count < 3 ? "Restarting…" : "Open logs or restart services.")" }
        else { voiceStatus = "Voice stopped. \(count < 3 ? "Restarting…" : "Open logs or restart services.")" }
        guard count < 3 else { return }
        retryCounts[kind] = count + 1
        Task {
            try? await Task.sleep(nanoseconds: UInt64(2 << count) * 1_000_000_000)
            guard generation == run && !quitting else { return }
            if kind == "backend" {
                do { try await startBackend(run: run) } catch { assistantStatus = error.localizedDescription }
            } else { await startSpeech(run: run) }
        }
    }

    func textBinding(_ field: SettingField) -> Binding<String> {
        Binding(get: { self.values[field.id, default: field.default].text }, set: { self.values[field.id] = .string($0) })
    }
    func booleanBinding(_ field: SettingField) -> Binding<Bool> {
        Binding(get: { self.values[field.id, default: field.default].boolean }, set: { self.values[field.id] = .bool($0) })
    }
    func choosePath(_ field: SettingField) {
        let panel = NSOpenPanel()
        panel.canChooseDirectories = field.id != "google_client_secrets_file"
        panel.canChooseFiles = !panel.canChooseDirectories
        panel.canCreateDirectories = panel.canChooseDirectories
        panel.message = field.id == "data_dir" ? "Select assistant data. Stop the old assistant before using its existing folder." : "Choose \(field.label.lowercased())."
        if panel.runModal() == .OK, let url = panel.url { values[field.id] = .string(url.path) }
    }
    func importSettings() {
        let panel = NSOpenPanel(); panel.showsHiddenFiles = true
        panel.canChooseFiles = true; panel.canChooseDirectories = false
        panel.message = "Choose the existing assistant’s .env file. This previews settings without starting imported work or editing that file."
        guard panel.runModal() == .OK, let url = panel.url else { return }
        busy = true
        Task {
            defer { busy = false }
            do {
                let input = try JSONEncoder().encode(["path": url.path])
                let result = try await runtime.tool("import", input: input)
                values = try JSONDecoder().decode([String: JSONValue].self, from: result)
                pendingImport = true
                message = "Imported into this unsaved draft. Stop the old assistant before applying. Live mode resumes queued and background model work using your existing limits."
            } catch { message = error.localizedDescription }
        }
    }
    func apply() {
        busy = true
        Task {
            defer { busy = false }
            do {
                let result = try await runtime.tool("validate", input: JSONEncoder().encode(values))
                let normalized = try JSONDecoder().decode([String: JSONValue].self, from: result)
                if normalized["speech"] == .string("local") && manageSpeech { _ = try managedSpeechPort(normalized) }
                let changedFolder = normalized["data_dir"] != preferences.settings["data_dir"]
                let isExisting = FileManager.default.fileExists(atPath: (normalized["data_dir"]?.text ?? "") + "/assistant.sqlite3")
                if pendingImport || (changedFolder && isExisting) {
                    let alert = NSAlert()
                    alert.messageText = "Apply settings and start this installation?"
                    alert.informativeText = "Stop any older assistant using the selected data folder first. Live mode can resume queued and background model work within your saved spending limits. Save unfinished edits before restarting."
                    alert.addButton(withTitle: "Cancel"); alert.addButton(withTitle: "Apply and start")
                    guard alert.runModal() == .alertSecondButtonReturn else { return }
                }
                let updated = Preferences(settings: normalized, manageSpeech: manageSpeech)
                try store.save(updated)
                preferences = updated; values = normalized; pendingImport = false
                retryCounts = [:]; message = "Settings saved. Restarting services…"
                await restart()
                message = ready ? "Settings saved and assistant restarted." : "Settings saved. Resolve the startup issue below, then restart services."
            } catch { message = error.localizedDescription }
        }
    }
    func setLogin(_ enabled: Bool) {
        do {
            if enabled { try SMAppService.mainApp.register() } else { try SMAppService.mainApp.unregister() }
            loginEnabled = SMAppService.mainApp.status == .enabled
            if enabled && !loginEnabled { message = "Allow Personal Assistant in macOS System Settings → General → Login Items."; SMAppService.openSystemSettingsLoginItems() }
        } catch { message = "Could not change startup: \(error.localizedDescription)" }
    }
    func resetDraft() {
        values = preferences.settings; manageSpeech = preferences.manageSpeech
        pendingImport = false; message = "Unsaved changes discarded."
    }
}

struct WebSurface: NSViewRepresentable {
    let view: WKWebView
    func makeNSView(context: Context) -> WKWebView { view }
    func updateNSView(_ nsView: WKWebView, context: Context) {}
}

struct MainView: View {
    @ObservedObject var controller: Controller
    var body: some View {
        VStack(spacing: 0) {
            if controller.windowChrome.showsHeader {
              HStack(spacing: 16) {
                Label("Personal Assistant", systemImage: "book.closed").font(.headline)
                Spacer()
                Text(controller.voiceStatus).font(.caption).foregroundStyle(.secondary).lineLimit(2)
                Button("Focus…") { controller.focus.showWindow() }
                Button("Settings…") { controller.showSettings() }
              }.padding(.horizontal, 20).padding(.vertical, 10)
              Divider()
            }
            if controller.ready { WebSurface(view: controller.browser(settings: false)).frame(maxWidth: .infinity, maxHeight: .infinity).onDisappear { controller.setReadingFocus(false) } }
            else {
                VStack(spacing: 20) {
                    Image(systemName: "book.closed").font(.system(size: 42)).foregroundStyle(.secondary)
                    Text(controller.assistantStatus).font(.title3).multilineTextAlignment(.center).frame(maxWidth: 540)
                    HStack { Button("Settings…") { controller.showSettings() }; Button("Restart services") { controller.restartMenu() }; Button("Open logs") { controller.openLogs() } }
                    Text("Closing this window keeps the assistant running. Choose Quit Personal Assistant to stop it.")
                        .font(.callout).foregroundStyle(.secondary).multilineTextAlignment(.center).frame(maxWidth: 480)
                }.frame(maxWidth: .infinity, maxHeight: .infinity).padding(40)
            }
        }.padding(.top, controller.chromeTopInset)
    }
}

struct SettingsView: View {
    @ObservedObject var controller: Controller
    private let sections = ["Mac and startup", "Assistant settings", "Focus and notifications", "Models and keys", "Local voice", "Connections", "Storage and backups", "Advanced"]
    var body: some View {
        NavigationSplitView {
            List(sections, id: \.self, selection: $controller.selection) { section in Text(section).tag(section) }
                .navigationSplitViewColumnWidth(min: 180, ideal: 205, max: 240)
        } detail: {
            VStack(alignment: .leading, spacing: 0) {
                if controller.selection == "Focus and notifications" {
                    FocusView(focus: controller.focus)
                } else if controller.selection == "Assistant settings" {
                    if controller.ready { WebSurface(view: controller.browser(settings: true)).frame(maxWidth: .infinity, maxHeight: .infinity) }
                    else { Text("Start the assistant to change its conversation, spending, voice and library preferences. Mac configuration remains available in the sidebar.").padding(28).frame(maxWidth: .infinity, maxHeight: .infinity) }
                } else {
                    Form {
                        Section {
                            Text(controller.selection ?? "Mac and startup").font(.title2).fontWeight(.semibold)
                            if controller.selection == "Mac and startup" { startup }
                            else {
                                ForEach(controller.fields.filter { $0.group == controller.selection }) { field in fieldRow(field) }
                                if controller.selection == "Local voice" {
                                    Text("The bundled server starts automatically when speech is Local and Manage local voice is on. Kokoro and Whisper download their models on first use (roughly 2 GB). Server readiness does not mean models have finished downloading.").font(.callout).foregroundStyle(.secondary)
                                }
                            }
                        }
                    }.formStyle(.grouped).disabled(controller.busy)
                    Divider()
                    VStack(alignment: .leading, spacing: 10) {
                        if !controller.message.isEmpty { Text(controller.message).font(.callout).textSelection(.enabled).accessibilityAddTraits(.updatesFrequently) }
                        HStack {
                            Button("Import .env…") { controller.importSettings() }
                            Button("Discard changes") { controller.resetDraft() }
                            Spacer()
                            if controller.busy { ProgressView().controlSize(.small) }
                            Button("Apply and restart") { controller.apply() }.buttonStyle(.borderedProminent)
                        }.disabled(controller.busy)
                        Text("Save unfinished work before restarting. API keys are stored in macOS Keychain.").font(.caption).foregroundStyle(.secondary)
                    }.padding(20)
                }
            }
        }
    }
    @ViewBuilder private var startup: some View {
        Toggle("Start at login", isOn: Binding(get: { controller.loginEnabled }, set: { controller.setLogin($0) }))
        Toggle("Manage local voice", isOn: $controller.manageSpeech)
        Text("Starts and stops the bundled speech server. Turn this off when you run your own server.").font(.callout).foregroundStyle(.secondary)
        LabeledContent("Assistant", value: controller.assistantStatus)
        LabeledContent("Speech", value: controller.voiceStatus)
        Text("Close the window to keep the assistant and enabled local voice running in the menu bar. Quit Personal Assistant stops both. Background work pauses while your Mac sleeps.").font(.callout).foregroundStyle(.secondary)
        Text("First setup: choose your models and keys, enable local voice if wanted, then Apply and restart. Demo mode makes no model calls.").font(.callout)
        HStack { Button("Open logs") { controller.openLogs() }; Button("Show data folder") {
            let path = controller.values["data_dir"]?.text ?? controller.runtime.support.appendingPathComponent("data").path
            NSWorkspace.shared.open(URL(fileURLWithPath: path))
        } }
    }
    @ViewBuilder private func fieldRow(_ field: SettingField) -> some View {
        VStack(alignment: .leading, spacing: 7) {
            if field.kind == "boolean" { Toggle(field.label, isOn: controller.booleanBinding(field)) }
            else if !field.choices.isEmpty {
                Picker(field.label, selection: controller.textBinding(field)) {
                    ForEach(field.choices, id: \.self) { Text($0.capitalized).tag($0) }
                }
            } else {
                VStack(alignment: .leading, spacing: 8) {
                    Text(field.label)
                    HStack {
                        if field.secret { SecureField(field.label, text: controller.textBinding(field)).labelsHidden().accessibilityLabel(field.label).textFieldStyle(.roundedBorder) }
                        else { TextField(field.label, text: controller.textBinding(field)).labelsHidden().accessibilityLabel(field.label).textFieldStyle(.roundedBorder) }
                        if ["data_dir", "backup_dir", "practice_dir", "practice_catalog", "google_client_secrets_file"].contains(field.id) {
                            Button("Choose…") { controller.choosePath(field) }
                        }
                        if field.secret { Button("Clear") { controller.values[field.id] = .null }.help("Remove this key when you apply changes") }
                    }.frame(minWidth: 240)
                }.accessibilityElement(children: .contain)
            }
            if !field.help.isEmpty { Text(field.help).font(.caption).foregroundStyle(.secondary) }
        }.padding(.vertical, 3)
    }
}

@MainActor final class BrowserDelegate: NSObject, WKNavigationDelegate, WKUIDelegate, WKDownloadDelegate, WKScriptMessageHandler {
    let policy: OriginPolicy
    let openSettings: (() -> Void)?
    let onReadingFocus: ((Bool) -> Void)?
    let onFailure: (String) -> Void
    init(port: Int, openSettings: (() -> Void)?, onReadingFocus: ((Bool) -> Void)?, onFailure: @escaping (String) -> Void) { policy = OriginPolicy(port: port); self.openSettings = openSettings; self.onReadingFocus = onReadingFocus; self.onFailure = onFailure }
    func webView(_ webView: WKWebView, didStartProvisionalNavigation navigation: WKNavigation!) { onReadingFocus?(false) }
    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) { onReadingFocus?(false); onFailure(error.localizedDescription) }
    func webView(_ webView: WKWebView, didFail navigation: WKNavigation!, withError error: Error) { onReadingFocus?(false); onFailure(error.localizedDescription) }
    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) { onReadingFocus?(false); onFailure("The window’s web process stopped. Restart services to reopen it.") }
    func userContentController(_ userContentController: WKUserContentController, didReceive message: WKScriptMessage) {
        guard message.frameInfo.isMainFrame, let url = message.frameInfo.request.url, policy.isLocal(url) else { return }
        switch message.name {
        case "openSettings": openSettings?()
        case "readingFocus":
            let origin = message.frameInfo.securityOrigin
            guard let focused = WindowChromeState.readingFocusMessage(body: message.body, mainFrame: message.frameInfo.isMainFrame,
                url: message.frameInfo.request.url, originProtocol: origin.protocol, originHost: origin.host, originPort: origin.port, policy: policy) else { return }
            onReadingFocus?(focused)
        default: break
        }
    }
    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction, decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        guard let url = action.request.url else { decisionHandler(.cancel); return }
        if policy.isLocal(url) { decisionHandler(action.shouldPerformDownload ? .download : .allow); return }
        if action.shouldPerformDownload, let source = action.sourceFrame.request.url,
           policy.canDownloadBlob(url, source: source, mainFrame: action.sourceFrame.isMainFrame) {
            decisionHandler(.download); return
        }
        if action.targetFrame?.isMainFrame == false && ["about", "blob"].contains(url.scheme ?? "") { decisionHandler(.allow); return }
        if policy.canOpenExternally(url) { NSWorkspace.shared.open(url) }
        decisionHandler(.cancel)
    }
    func webView(_ webView: WKWebView, decidePolicyFor response: WKNavigationResponse, decisionHandler: @escaping (WKNavigationResponsePolicy) -> Void) {
        decisionHandler(response.canShowMIMEType ? .allow : .download)
    }
    func webView(_ webView: WKWebView, navigationAction: WKNavigationAction, didBecome download: WKDownload) { download.delegate = self }
    func webView(_ webView: WKWebView, navigationResponse: WKNavigationResponse, didBecome download: WKDownload) { download.delegate = self }
    func download(_ download: WKDownload, decideDestinationUsing response: URLResponse, suggestedFilename: String, completionHandler: @escaping (URL?) -> Void) {
        let panel = NSSavePanel(); panel.nameFieldStringValue = (suggestedFilename as NSString).lastPathComponent
        panel.begin { result in completionHandler(result == .OK ? panel.url : nil) }
    }
    func webView(_ webView: WKWebView, createWebViewWith configuration: WKWebViewConfiguration, for action: WKNavigationAction, windowFeatures: WKWindowFeatures) -> WKWebView? {
        if let url = action.request.url {
            if policy.isLocal(url) { webView.load(action.request) }
            else if policy.canOpenExternally(url) { NSWorkspace.shared.open(url) }
        }
        return nil
    }
    func webView(_ webView: WKWebView, runOpenPanelWith parameters: WKOpenPanelParameters, initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping ([URL]?) -> Void) {
        guard frame.isMainFrame, let url = frame.request.url, policy.isLocal(url) else { completionHandler(nil); return }
        let panel = NSOpenPanel(); panel.allowsMultipleSelection = parameters.allowsMultipleSelection
        panel.canChooseDirectories = parameters.allowsDirectories
        panel.begin { result in completionHandler(result == .OK ? panel.urls : nil) }
    }
    func webView(_ webView: WKWebView, requestMediaCapturePermissionFor origin: WKSecurityOrigin, initiatedByFrame frame: WKFrameInfo, type: WKMediaCaptureType, decisionHandler: @escaping (WKPermissionDecision) -> Void) {
        guard frame.isMainFrame, origin.protocol == "http", origin.host == "127.0.0.1", origin.port == policy.port, type == .microphone else { decisionHandler(.deny); return }
        decisionHandler(.prompt)
    }
}

@main struct AssistantMain {
    @MainActor static func main() {
        let app = NSApplication.shared
        do {
            guard let resources = Bundle.main.resourceURL else { throw AppError.message("App resources are missing. Rebuild or reinstall Personal Assistant.") }
            let support = ProcessInfo.processInfo.environment["ASSISTANT_DESKTOP_HOME"].map { URL(fileURLWithPath: $0) }
                ?? FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0].appendingPathComponent("Personal Assistant")
            let controller = try Controller(resources: resources, support: support)
            app.delegate = controller
            app.setActivationPolicy(.regular)
            withExtendedLifetime(controller) { app.run() }
        } catch {
            if error.localizedDescription == "Assistant is already running." {
                let root = ProcessInfo.processInfo.environment["ASSISTANT_DESKTOP_HOME"] ?? (FileManager.default.homeDirectoryForCurrentUser.path + "/Library/Application Support/Personal Assistant")
                DistributedNotificationCenter.default().postNotificationName(.init("com.personal-assistant.desktop.open"), object: root)
            } else {
                let alert = NSAlert(); alert.messageText = "Personal Assistant could not open"
                alert.informativeText = error.localizedDescription; alert.runModal()
            }
        }
    }
}
