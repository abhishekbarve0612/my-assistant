import Foundation

final class TestVault: SecretVault {
    var bytes: Data?
    var failNext = false
    func read() throws -> Data? { bytes }
    func write(_ data: Data?) throws {
        if failNext { failNext = false; throw AppError.message("Keychain unavailable") }
        bytes = data
    }
}

@main struct CoreTests {
    @MainActor static func main() async throws {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        let runtime = Runtime(resources: root.appendingPathComponent("Resources with spaces"), support: root)
        precondition(runtime.environment(speech: true)["PATH"]!.hasPrefix(runtime.resources.appendingPathComponent("bin").path + ":"), "speech cannot discover bundled audio codecs")
        defer { try? FileManager.default.removeItem(at: root) }
        precondition(runtime.checkout == nil, "no dev-source.txt means the bundled copy runs")
        precondition(runtime.appRoot.path == runtime.resources.appendingPathComponent("app").path)
        try FileManager.default.createDirectory(at: root, withIntermediateDirectories: true)
        let source = root.appendingPathComponent("checkout")
        try FileManager.default.createDirectory(at: source.appendingPathComponent("src/assistant"), withIntermediateDirectories: true)
        FileManager.default.createFile(atPath: source.appendingPathComponent("src/assistant/__init__.py").path, contents: Data())
        try (source.path + "\n").write(to: root.appendingPathComponent("dev-source.txt"), atomically: true, encoding: .utf8)
        precondition(runtime.checkout?.path == source.path, "dev-source.txt should select the checkout")
        precondition(runtime.environment()["PYTHONPATH"]!.hasPrefix(source.appendingPathComponent("src").path + ":"), "the checkout's src must lead PYTHONPATH")
        try "/nowhere/at/all".write(to: root.appendingPathComponent("dev-source.txt"), atomically: true, encoding: .utf8)
        precondition(runtime.checkout == nil, "a checkout that is gone must fall back to the bundled copy")
        try FileManager.default.removeItem(at: root.appendingPathComponent("dev-source.txt"))
        let vault = TestVault()
        let store = ConfigurationStore(root: root, vault: vault, secretNames: ["openai_api_key"])
        let values: [String: JSONValue] = ["port": .number(8123), "openai_api_key": .string("private-test-key")]
        try store.save(Preferences(settings: values, manageSpeech: false))
        let text = try String(contentsOf: root.appendingPathComponent("settings.json"), encoding: .utf8)
        precondition(!text.contains("private-test-key"), "secret leaked to preferences")
        precondition(!text.contains("openai_api_key"), "secret should live only in Keychain")
        let saved = try store.load()
        precondition(saved.settings["openai_api_key"] == .string("private-test-key"))
        precondition(saved.settings["port"] == .number(8123))
        precondition(saved.manageSpeech == false)
        vault.failNext = true
        do {
            try store.save(Preferences(settings: ["port": .number(9000)], manageSpeech: true))
            fatalError("save succeeded after vault failure")
        } catch {}
        let afterFailure = try store.load()
        precondition(afterFailure.settings["port"] == .number(8123), "failed save replaced settings")
        let origin = OriginPolicy(port: 8123)
        precondition(origin.isLocal(URL(string: "http://127.0.0.1:8123/settings")!))
        for wrong in ["http://127.0.0.1:8000/", "https://evil.example/", "file:///etc/passwd", "http://127.0.0.1.evil.example:8123/"] {
            precondition(!origin.isLocal(URL(string: wrong)!))
        }
        precondition(origin.canOpenExternally(URL(string: "https://example.com/notes")!))
        precondition(!origin.canOpenExternally(URL(string: "file:///etc/passwd")!))
        precondition(origin.canDownloadBlob(URL(string: "blob:http://127.0.0.1:8123/uuid")!, source: URL(string: "http://127.0.0.1:8123/settings")!, mainFrame: true))
        precondition(!origin.canDownloadBlob(URL(string: "blob:http://evil.example/uuid")!, source: URL(string: "http://127.0.0.1:8123/settings")!, mainFrame: true))
        precondition(!origin.canDownloadBlob(URL(string: "blob:http://127.0.0.1:8123/uuid")!, source: URL(string: "about:srcdoc")!, mainFrame: false))
        let coordinator = StopCoordinator()
        var stops = 0
        let first = Task { await coordinator.run { stops += 1; try? await Task.sleep(nanoseconds: 100_000_000) } }
        await Task.yield()
        let second = Task { await coordinator.run { stops += 1 } }
        await first.value; await second.value
        precondition(stops == 1, "overlapping restart did not await the same shutdown")
        let lock = try InstanceLock(path: root.appendingPathComponent("instance.lock"))
        do {
            _ = try InstanceLock(path: root.appendingPathComponent("instance.lock"))
            fatalError("duplicate instance acquired lock")
        } catch {}
        withExtendedLifetime(lock) {}
        var taskFocus = FocusSession(taskID: "task", targetSeconds: 2, mode: .guardApps, allowed: ["work.editor"])
        precondition(taskFocus.decision(appID: "video.app", regular: true) == .returnToAssistant)
        precondition(taskFocus.decision(appID: "work.editor", regular: true) == .allow)
        for app in ["com.apple.systempreferences", "com.apple.finder", "com.apple.ActivityMonitor", "com.apple.Terminal"] {
            precondition(taskFocus.decision(appID: app, regular: true) == .allow)
        }
        precondition(taskFocus.decision(appID: nil, regular: false) == .allow)
        taskFocus.tick(delta: 1, working: true, idle: 0, userActive: true)
        taskFocus.tick(delta: 30, working: true, idle: 999, userActive: true)
        taskFocus.tick(delta: 30, working: true, idle: 0, userActive: false)
        precondition(taskFocus.focusedSeconds == 1, "idle/sleep was counted as work")
        taskFocus.tick(delta: 1, working: true, idle: 0, userActive: true)
        precondition(taskFocus.remaining == 0 && taskFocus.phase == .running, "timer completed a linked task")
        taskFocus.pause()
        precondition(taskFocus.decision(appID: "video.app", regular: true) == .allow)
        taskFocus.resume()
        taskFocus.observeTask(state: "completed")
        precondition(taskFocus.phase == .taskCompleted)
        var missing = FocusSession(taskID: "task", targetSeconds: 60, mode: .guardApps, allowed: [])
        missing.observeTask(state: nil)
        precondition(missing.phase == .suspended)
        precondition(missing.decision(appID: "video.app", regular: true) == .allow)
        for state in ["dropped", "deferred", "unknown"] {
            var inactive = FocusSession(taskID: "task", targetSeconds: 60, mode: .guardApps, allowed: [])
            inactive.observeTask(state: state)
            precondition(inactive.phase == .suspended && inactive.decision(appID: "video.app", regular: true) == .allow)
        }
        var timer = FocusSession(taskID: nil, targetSeconds: 2, mode: .guardApps, allowed: [])
        timer.tick(delta: 500, working: true, idle: 0, userActive: true)
        precondition(timer.focusedSeconds <= 2 && timer.phase == .intervalFinished)
        timer.end()
        precondition(timer.decision(appID: "video.app", regular: true) == .allow)
        print("Focus task/timer, idle/sleep, allowlist, break and emergency-exit tests passed")
        print("Native configuration, rollback, origin and instance-lock tests passed")
    }
}
