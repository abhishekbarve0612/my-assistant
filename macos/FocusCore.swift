import Foundation

enum FocusMode: String, Codable { case remind, guardApps }
enum FocusPhase: String { case running, paused, suspended, taskCompleted, intervalFinished, ended }
enum FocusDecision { case allow, nudge, returnToAssistant }

struct FocusSession {
    static let systemExceptions: Set<String> = [
        "com.personal-assistant.desktop", "com.apple.systempreferences", "com.apple.finder",
        "com.apple.ActivityMonitor", "com.apple.Terminal", "com.apple.loginwindow",
        "com.apple.SecurityAgent", "com.apple.controlcenter", "com.apple.systemuiserver",
    ]
    let id = UUID()
    let taskID: String?
    let targetSeconds: Double
    let mode: FocusMode
    let allowed: Set<String>
    private(set) var phase = FocusPhase.running
    private(set) var focusedSeconds: Double = 0
    var remaining: Double { max(0, targetSeconds - focusedSeconds) }
    var active: Bool { phase == .running || phase == .paused }
    func isWorkApp(_ id: String?) -> Bool {
        id == "com.personal-assistant.desktop" || id.map { allowed.contains($0) } == true
    }
    func decision(appID: String?, regular: Bool) -> FocusDecision {
        guard phase == .running, regular else { return .allow }
        if isWorkApp(appID) || appID.map({ Self.systemExceptions.contains($0) }) == true { return .allow }
        return mode == .guardApps ? .returnToAssistant : .nudge
    }
    mutating func tick(delta: Double, working: Bool, idle: Double, userActive: Bool) {
        guard phase == .running, working, idle < 300, userActive, delta.isFinite, delta > 0 else { return }
        focusedSeconds += min(delta, 2)
        if taskID == nil && remaining <= 0 { phase = .intervalFinished }
    }
    mutating func observeTask(state: String?) {
        guard taskID != nil, active else { return }
        if state == "completed" { phase = .taskCompleted }
        else if state != "accepted" && state != "in_progress" { phase = .suspended }
    }
    mutating func pause() { if phase == .running { phase = .paused } }
    mutating func resume() { if phase == .paused || phase == .suspended { phase = .running } }
    mutating func suspend() { if active { phase = .suspended } }
    mutating func end() { phase = .ended }
}

struct FocusTask: Decodable, Identifiable {
    let id: String
    let title: String
    let state: String
    let finish_condition: String
    var eligible: Bool { state == "accepted" || state == "in_progress" }
}

struct WorkApplication: Codable, Identifiable {
    let id: String
    let name: String
}

struct FocusOptions: Codable {
    var mode = FocusMode.remind
    var minutes = 25
    var floating = true
    var allowed: [WorkApplication] = []
}

struct FocusBackend {
    let origin: URL
    let instance: String
    let dataFolder: String
}
