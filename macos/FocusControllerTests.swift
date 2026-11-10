import Foundation

@main struct FocusControllerTests {
    @MainActor static func main() async throws {
        let port = CommandLine.arguments[1]
        let focus = FocusController()
        focus.options.floating = false
        focus.backendProvider = {
            FocusBackend(origin: URL(string: "http://127.0.0.1:\(port)")!,
                         instance: "test-instance", dataFolder: "disposable-test-data")
        }
        focus.start()
        focus.end()
        try await Task.sleep(nanoseconds: 700_000_000)
        precondition(focus.session?.phase != .running, "queued startup undid Emergency stop")
        focus.selectedTask = "one"
        focus.start()
        try await Task.sleep(nanoseconds: 700_000_000)
        precondition(focus.session?.taskID == "one" && focus.session?.phase == .running)
        focus.takeBreak()
        precondition(focus.session?.phase == .paused)
        _ = try await URLSession.shared.data(from: URL(string: "http://127.0.0.1:\(port)/complete")!)
        await focus.refreshTasks()
        precondition(focus.session?.phase == .taskCompleted,
                     "completion was not observed from the unfiltered task list")
        focus.end()
        print("Native pending-start cancellation, task polling, break and completion tests passed")
    }
}
