import AppKit
import SwiftUI
import UserNotifications
import CoreGraphics
import UniformTypeIdentifiers

@MainActor final class FocusController: NSObject, ObservableObject, UNUserNotificationCenterDelegate {
    @Published var options = FocusOptions()
    @Published var selectedTask = ""
    @Published var tasks: [FocusTask] = []
    @Published var session: FocusSession?
    @Published var title = ""
    @Published var message = "Choose a task or a timer-only interval. Nothing is restricted until you start."
    @Published var busy = false
    @Published var notifications = false
    var backendProvider: (() -> FocusBackend?)?
    var openAssistant: (() -> Void)?
    var statusChanged: ((String) -> Void)?
    private var window: NSWindow?
    private var strip: NSPanel?
    private var timer: Timer?
    private var tokens: [NSObjectProtocol] = []
    private var root: URL?
    private var scope: String?
    private var generation = UUID()
    private var queryInFlight = false
    private var lastTasksInstance: String?
    private var userActive = true
    private var lastTick = ProcessInfo.processInfo.systemUptime
    private var lastNudge: TimeInterval = 0
    private var lastRedirect: TimeInterval = 0
    private var breakUntil: Date?
    private var breakReminder = false
    private var ticks = 0

    func setup(root: URL) {
        self.root = root
        if let data = try? Data(contentsOf: root.appendingPathComponent("focus-preferences.json")),
           let saved = try? JSONDecoder().decode(FocusOptions.self, from: data) {
            options = saved
            options.minutes = min(180, max(1, options.minutes))
        }
        UNUserNotificationCenter.current().delegate = self
        Task { notifications = await UNUserNotificationCenter.current().notificationSettings().authorizationStatus == .authorized }
        let center = NSWorkspace.shared.notificationCenter
        tokens.append(center.addObserver(forName: NSWorkspace.didActivateApplicationNotification, object: nil, queue: .main) { [weak self] note in
            guard let app = note.userInfo?[NSWorkspace.applicationUserInfoKey] as? NSRunningApplication else { return }
            Task { @MainActor in self?.activated(app) }
        })
        for name in [NSWorkspace.willSleepNotification, NSWorkspace.sessionDidResignActiveNotification] {
            tokens.append(center.addObserver(forName: name, object: nil, queue: .main) { [weak self] _ in
                Task { @MainActor in self?.userActive = false; self?.strip?.orderOut(nil) }
            })
        }
        for name in [NSWorkspace.didWakeNotification, NSWorkspace.sessionDidBecomeActiveNotification] {
            tokens.append(center.addObserver(forName: name, object: nil, queue: .main) { [weak self] _ in
                Task { @MainActor in
                    self?.userActive = true; self?.lastTick = ProcessInfo.processInfo.systemUptime
                    self?.updateStrip()
                    self?.checkForeground()
                }
            })
        }
        tokens.append(NotificationCenter.default.addObserver(forName: NSApplication.didChangeScreenParametersNotification, object: nil, queue: .main) { [weak self] _ in
            Task { @MainActor in self?.positionStrip() }
        })
        timer = Timer.scheduledTimer(withTimeInterval: 1, repeats: true) { [weak self] _ in
            Task { @MainActor in self?.tick() }
        }
    }

    func showWindow() {
        if window == nil {
            let w = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 740, height: 760), styleMask: [.titled, .closable, .resizable, .miniaturizable], backing: .buffered, defer: false)
            w.title = "Focus session"; w.minSize = NSSize(width: 620, height: 600)
            w.isReleasedWhenClosed = false; w.center(); w.setFrameAutosaveName("AssistantFocus")
            w.contentView = NSHostingView(rootView: FocusView(focus: self)); window = w
        }
        window?.makeKeyAndOrderFront(nil); NSApp.activate(ignoringOtherApps: true)
        Task { await refreshTasks() }
    }

    var timerText: String {
        guard let session else { return "Focus" }
        let remaining = Int(ceil(session.remaining))
        return String(format: "%02d:%02d", remaining / 60, remaining % 60)
    }
    var phaseText: String {
        guard let session else { return "Ready when you are" }
        switch session.phase {
        case .running: return session.remaining == 0 ? "Time reached · finish your task" : "\(session.mode == .guardApps ? "Guard" : "Reminder") · focused-app time"
        case .paused: return breakReminder ? "Break timer finished · resume when ready" : "On a break · restrictions paused"
        case .suspended: return "Focus suspended · restrictions off"
        case .taskCompleted: return "Task marked completed · guard released"
        case .intervalFinished: return "Focus interval finished"
        case .ended: return "Focus ended · restrictions off"
        }
    }
    var stripText: String {
        if session?.phase == .running, session?.mode == .remind,
           ProcessInfo.processInfo.systemUptime - lastNudge < 15 {
            return "Outside work apps · return when ready"
        }
        return phaseText
    }
    var active: Bool { session?.active == true }

    private func readTasks(from backend: FocusBackend) async throws -> [FocusTask] {
        let network = URLSession(configuration: .ephemeral)
        defer { network.invalidateAndCancel() }
        func get(_ path: String) async throws -> Data {
            var request = URLRequest(url: backend.origin.appendingPathComponent(path))
            request.timeoutInterval = 4
            request.cachePolicy = .reloadIgnoringLocalCacheData
            let (data, response) = try await network.data(for: request)
            guard (response as? HTTPURLResponse)?.statusCode == 200 else { throw AppError.message("Assistant task status is unavailable.") }
            return data
        }
        let identity = try JSONDecoder().decode([String: String].self, from: await get("desktop-ready"))
        guard identity["instance"] == backend.instance else { throw AppError.message("Assistant service identity changed.") }
        struct Response: Decodable { let items: [FocusTask] }
        return try JSONDecoder().decode(Response.self, from: await get("api/v1/actions")).items
    }

    func refreshTasks() async {
        guard !queryInFlight else { return }
        guard let backend = backendProvider?() else {
            suspend("Start the assistant to load task status. Guard is off."); return
        }
        let requestGeneration = generation
        let sessionID = session?.id
        queryInFlight = true
        defer { queryInFlight = false }
        do {
            let all = try await readTasks(from: backend)
            guard requestGeneration == generation, sessionID == session?.id else { return }
            guard backendProvider?()?.instance == backend.instance else { suspend("The assistant restarted. Resume focus explicitly when ready."); return }
            tasks = all
            lastTasksInstance = backend.instance
            if let taskID = session?.taskID, session?.active == true {
                if scope != backend.dataFolder { suspend("The data folder changed. End focus and choose a task from this library."); return }
                session?.observeTask(state: all.first { $0.id == taskID }?.state)
                if session?.phase == .taskCompleted {
                    message = "The selected task is marked completed in Assistant. This is your reported completion, not an automatic assessment of your work."
                    notify("Task completed", body: "Your selected task was marked completed. The focus guard is released.")
                } else if session?.phase == .suspended {
                    message = "The selected task was removed, deferred, dropped, or is no longer active. Guard is off. Choose another task or end focus."
                }
                updateStrip()
            }
        } catch {
            guard requestGeneration == generation else { return }
            lastTasksInstance = nil
            suspend("Could not verify your task. Guard is off; use Refresh tasks and Resume after the assistant is available.")
        }
    }

    func start() {
        guard !busy && !active else { return }
        let requestedGeneration = generation
        busy = true
        Task {
            defer { busy = false }
            await refreshTasks()
            let taskID = selectedTask.isEmpty ? nil : selectedTask
            guard let backend = backendProvider?() else { message = "Start the assistant before starting focus."; return }
            guard requestedGeneration == generation, lastTasksInstance == backend.instance else {
                message = "Could not verify current tasks. Refresh tasks before starting focus."; return
            }
            if let taskID, !tasks.contains(where: { $0.id == taskID && $0.eligible }) {
                message = "Choose an accepted or in-progress task. Refresh tasks after accepting one in Assistant."; return
            }
            if options.mode == .guardApps {
                let alert = NSAlert()
                alert.messageText = "Start the focus guard?"
                alert.informativeText = "Switching to other apps brings Assistant forward. Choose all your work apps below first. Finder, System Settings, Activity Monitor and Terminal stay available. Break, Emergency stop and Quit always release the guard. Browsers allow all their websites."
                alert.addButton(withTitle: "Cancel"); alert.addButton(withTitle: "Start guard")
                guard alert.runModal() == .alertSecondButtonReturn else { return }
            }
            guard requestedGeneration == generation, backendProvider?()?.instance == backend.instance else { return }
            generation = UUID(); scope = backend.dataFolder
            session = FocusSession(taskID: taskID, targetSeconds: Double(options.minutes * 60), mode: options.mode, allowed: Set(options.allowed.map(\.id)))
            title = tasks.first { $0.id == taskID }?.title ?? "Focused interval"
            lastTick = ProcessInfo.processInfo.systemUptime; lastNudge = 0; lastRedirect = 0
            message = taskID == nil ? "Timer-only session: reaching the time goal ends this interval, without completing a task." : "Mark the selected task completed in Assistant to release Guard. Reaching the time goal is a review point; it does not complete the task."
            saveOptions(); updateStrip()
            checkForeground()
        }
    }
    func takeBreak() {
        guard session?.phase == .running else { return }
        generation = UUID(); session?.pause(); breakUntil = Date().addingTimeInterval(300); breakReminder = false
        message = "Guard is paused. A reminder will mark five minutes; choose Resume when you’re ready."
        updateStrip()
    }
    func resume() {
        guard let current = session, [.paused, .suspended].contains(current.phase), !busy else { return }
        let requestedGeneration = generation
        busy = true
        Task {
            defer { busy = false }
            guard let backend = backendProvider?(), backend.dataFolder == scope else {
                message = "The assistant or data folder changed. End focus and choose your task again."; return
            }
            do {
                let all = try await readTasks(from: backend)
                guard session?.id == current.id, !quittingSession,
                      requestedGeneration == generation, backendProvider?()?.instance == backend.instance else { return }
                if let taskID = current.taskID {
                    guard let task = all.first(where: { $0.id == taskID }) else { message = "This task is no longer available. End focus and choose another."; return }
                    if task.state == "completed" {
                        session?.resume(); session?.observeTask(state: "completed")
                        message = "Task marked completed. Guard is released."; updateStrip(); return
                    }
                    guard task.eligible else { message = "This task is not active. End focus and choose another."; return }
                }
                generation = UUID(); session?.resume(); breakUntil = nil; breakReminder = false
                lastTick = ProcessInfo.processInfo.systemUptime
                message = "Focus resumed."; updateStrip()
                checkForeground()
            } catch { message = "Could not verify task status. Guard remains off." }
        }
    }
    private var quittingSession: Bool { session?.phase == .ended }
    func end() {
        generation = UUID(); session?.end(); breakUntil = nil
        message = "Focus ended. Restrictions are off; your task was not marked completed."
        strip?.orderOut(nil); statusChanged?("")
    }
    func suspend(_ reason: String) {
        generation = UUID(); session?.suspend(); breakUntil = nil
        message = reason; updateStrip()
    }
    func backendWillChange() { if session?.active == true { suspend("Services are restarting. Guard is off. Resume explicitly when the assistant is ready.") } }
    func shutdown() { end(); timer?.invalidate(); strip?.orderOut(nil) }

    private func activated(_ app: NSRunningApplication) {
        guard userActive, let session, session.phase == .running else { return }
        let decision = session.decision(appID: app.bundleIdentifier, regular: app.activationPolicy == .regular)
        let now = ProcessInfo.processInfo.systemUptime
        if decision == .returnToAssistant && now - lastRedirect > 1.5 {
            lastRedirect = now
            message = "Return to your selected task, take a break, or use Emergency stop."
            openAssistant?()
        } else if decision == .nudge && now - lastNudge > 60 {
            lastNudge = now
            message = "You switched outside your work apps. Return when ready, or take a deliberate break."
            notify("Focus reminder", body: "You switched outside your selected work apps. Return to your task when ready.")
        }
    }
    private func checkForeground() {
        if let app = NSWorkspace.shared.frontmostApplication { activated(app) }
    }
    private func tick() {
        let now = ProcessInfo.processInfo.systemUptime
        let delta = now - lastTick; lastTick = now
        guard session != nil else { return }
        if let until = breakUntil, Date() >= until {
            breakUntil = nil
            breakReminder = true
            message = "Your five-minute break timer finished. Resume focus when you’re ready; Guard is still off."
            notify("Break reminder", body: "Your five-minute break timer finished. Resume focus when you’re ready.")
        }
        let before = session?.remaining ?? 0
        let appID = NSWorkspace.shared.frontmostApplication?.bundleIdentifier
        let working = session?.isWorkApp(appID) == true
        let idle = CGEventSource.secondsSinceLastEventType(.combinedSessionState, eventType: CGEventType(rawValue: UInt32.max)!)
        session?.tick(delta: delta, working: working, idle: idle, userActive: userActive)
        if before > 0 && session?.remaining == 0 {
            notify("Focus time reached", body: session?.taskID == nil ? "Your focused interval finished." : "Review your selected task. The guard stays on until completion, a break, or Emergency stop.")
            if session?.taskID == nil { message = "Focus interval finished. Your tasks were not changed." }
        }
        if session?.active == true {
            let nudge = session?.mode == .remind && now - lastNudge < 15
            statusChanged?(session?.phase == .paused ? (breakReminder ? "Resume?" : "Break") : (nudge ? "↩ " : "") + timerText)
            ticks += 1
            if ticks % 5 == 0 { checkForeground(); Task { await refreshTasks() } }
        } else { statusChanged?("") }
        updateStrip()
    }

    func addWorkApp() {
        let panel = NSOpenPanel()
        panel.canChooseDirectories = false; panel.canChooseFiles = true
        panel.allowedContentTypes = [.applicationBundle]
        panel.allowsMultipleSelection = true; panel.directoryURL = URL(fileURLWithPath: "/Applications")
        panel.message = "Choose the apps you need for this task. Allowed browsers allow all websites."
        guard panel.runModal() == .OK else { return }
        for url in panel.urls {
            if let bundle = Bundle(url: url), let id = bundle.bundleIdentifier,
               !options.allowed.contains(where: { $0.id == id }) {
                options.allowed.append(WorkApplication(id: id, name: (bundle.object(forInfoDictionaryKey: "CFBundleDisplayName") as? String) ?? url.deletingPathExtension().lastPathComponent))
            }
        }
        saveOptions()
    }
    func addRunningApp(_ app: NSRunningApplication) {
        if let id = app.bundleIdentifier, !options.allowed.contains(where: { $0.id == id }) {
            options.allowed.append(WorkApplication(id: id, name: app.localizedName ?? "Work app")); saveOptions()
        }
    }
    private func saveOptions() {
        guard let root else { return }
        do {
            let path = root.appendingPathComponent("focus-preferences.json")
            try JSONEncoder().encode(options).write(to: path, options: .atomic)
            try FileManager.default.setAttributes([.posixPermissions: 0o600], ofItemAtPath: path.path)
        } catch { message = "This session can run, but focus preferences could not be saved." }
    }
    func enableNotifications() {
        Task {
            do {
                notifications = try await UNUserNotificationCenter.current().requestAuthorization(options: [.alert, .sound])
                message = notifications ? "Mac focus notifications are enabled. Your macOS Focus may silence them." : "Notifications are off. You can allow them in macOS System Settings → Notifications."
            } catch { message = "Could not request notification permission. Focus still works without notifications." }
        }
    }
    private func notify(_ title: String, body: String) {
        guard notifications else { return }
        let content = UNMutableNotificationContent()
        content.title = title; content.body = body; content.sound = .default
        let request = UNNotificationRequest(identifier: "assistant-focus-\(UUID().uuidString)", content: content, trigger: nil)
        UNUserNotificationCenter.current().add(request) { _ in }
    }
    nonisolated func userNotificationCenter(_ center: UNUserNotificationCenter, willPresent notification: UNNotification, withCompletionHandler completionHandler: @escaping (UNNotificationPresentationOptions) -> Void) { completionHandler([.banner, .sound]) }
    nonisolated func userNotificationCenter(_ center: UNUserNotificationCenter, didReceive response: UNNotificationResponse, withCompletionHandler completionHandler: @escaping () -> Void) {
        Task { @MainActor in self.showWindow() }; completionHandler()
    }

    private func updateStrip() {
        guard userActive, options.floating, session?.active == true else { strip?.orderOut(nil); return }
        if strip == nil {
            let panel = NSPanel(contentRect: NSRect(x: 0, y: 0, width: 420, height: 86), styleMask: [.nonactivatingPanel, .borderless], backing: .buffered, defer: false)
            panel.isFloatingPanel = true; panel.level = .floating
            panel.isOpaque = false; panel.backgroundColor = .clear; panel.hasShadow = true
            panel.hidesOnDeactivate = false; panel.isMovableByWindowBackground = true
            panel.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary]
            panel.contentView = NSHostingView(rootView: FocusStrip(focus: self)); strip = panel
        }
        positionStrip(); strip?.orderFrontRegardless()
    }
    private func positionStrip() {
        guard let screen = NSScreen.main, let strip else { return }
        let frame = screen.visibleFrame
        strip.setFrameOrigin(NSPoint(x: frame.midX - strip.frame.width / 2, y: frame.maxY - strip.frame.height - 10))
    }
}

struct FocusView: View {
    @ObservedObject var focus: FocusController
    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            Form {
                Section {
                    Text(focus.phaseText).font(.headline)
                    if focus.session != nil {
                        Text(focus.title).font(.title3)
                        Text(focus.timerText).font(.system(size: 38, weight: .medium, design: .monospaced))
                    }
                    Text(focus.message).font(.callout).textSelection(.enabled)
                    if focus.active || focus.session?.phase == .suspended {
                        HStack {
                            if focus.session?.phase == .running { Button("Take a 5-minute break") { focus.takeBreak() } }
                            else { Button("Resume focus") { focus.resume() } }
                            Button("Open Assistant") { focus.openAssistant?() }
                            Button("Emergency stop", role: .destructive) { focus.end() }
                        }.disabled(focus.busy)
                    }
                }
                Section("Your next session") {
                    Picker("Task", selection: $focus.selectedTask) {
                        Text("Timer only — no task completion").tag("")
                        ForEach(focus.tasks.filter(\.eligible)) { task in Text(task.title).tag(task.id) }
                    }
                    if let task = focus.tasks.first(where: { $0.id == focus.selectedTask }), !task.finish_condition.isEmpty {
                        Text("Finish condition: \(task.finish_condition)").font(.callout).foregroundStyle(.secondary)
                    }
                    Stepper("Focused-app minutes: \(focus.options.minutes)", value: $focus.options.minutes, in: 1...180)
                    Picker("Distraction response", selection: $focus.options.mode) {
                        Text("Reminder only").tag(FocusMode.remind)
                        Text("Guard — return me to Assistant").tag(FocusMode.guardApps)
                    }
                    Toggle("Show floating focus strip", isOn: $focus.options.floating)
                    HStack { Button("Refresh tasks") { Task { await focus.refreshTasks() } }; Button("Start focus") { focus.start() }.buttonStyle(.borderedProminent) }
                }.disabled(focus.active || focus.busy)
                Section("Allowed work apps") {
                    Text("Assistant is always a work app. Choose your editor or other tools before starting Guard. Finder, System Settings, Activity Monitor and Terminal always stay available.").font(.callout)
                    ForEach(focus.options.allowed) { app in
                        HStack { Text(app.name); Spacer(); Button("Remove") { focus.options.allowed.removeAll { $0.id == app.id } } }
                    }
                    HStack {
                        Button("Choose apps…") { focus.addWorkApp() }
                        Menu("Add a running app") {
                            ForEach(NSWorkspace.shared.runningApplications.filter { $0.activationPolicy == .regular && $0.bundleIdentifier != nil }, id: \.processIdentifier) { app in
                                Button(app.localizedName ?? "App") { focus.addRunningApp(app) }
                            }
                        }
                    }
                }.disabled(focus.active || focus.busy)
                Section("Mac integration") {
                    Button(focus.notifications ? "Notifications enabled" : "Enable Mac notifications…") { focus.enableNotifications() }.disabled(focus.notifications)
                    Link("Set up a Study Focus in macOS", destination: URL(string: "https://support.apple.com/guide/mac-help/mchl613dc43f/26/mac/26")!)
                    Link("Set stronger app and website limits with Screen Time", destination: URL(string: "https://support.apple.com/guide/mac-help/mchlca5139d2/26/mac/26")!)
                    Text("Guard brings Assistant forward; it is not an OS-level blocker. Allowed browsers allow every site. Quit ends Guard. macOS Focus controls notifications separately. Time pauses after five minutes idle, during sleep, and on breaks; foreground time does not prove a task was completed. No window titles, browsing history, screenshots or app-switch history are recorded.").font(.caption).foregroundStyle(.secondary)
                }
            }.formStyle(.grouped)
        }
    }
}

struct FocusStrip: View {
    @ObservedObject var focus: FocusController
    var body: some View {
        HStack(spacing: 12) {
            Image(systemName: "timer").font(.title2)
            VStack(alignment: .leading, spacing: 3) {
                Text(focus.stripText).font(.caption).lineLimit(1)
                Text(focus.title).font(.headline).lineLimit(1)
            }
            Spacer(minLength: 0)
            Text(focus.timerText).monospacedDigit()
            Menu {
                Button("Open focus session") { focus.showWindow() }
                if focus.session?.phase == .running { Button("Take a break") { focus.takeBreak() } }
                else { Button("Resume focus") { focus.resume() } }
                Button("Emergency stop", role: .destructive) { focus.end() }
            } label: { Image(systemName: "ellipsis.circle").font(.title3) }.menuStyle(.borderlessButton).frame(width: 24)
        }.padding(16).background(.ultraThinMaterial, in: RoundedRectangle(cornerRadius: 22))
    }
}
