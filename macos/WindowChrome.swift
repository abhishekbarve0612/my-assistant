import AppKit
import CoreFoundation

/// Reading Focus mirrors the web conversation layout, not a task Focus Guard session.
struct WindowChromeState {
    var readingFocus = false
    var fullScreen = false
    var immersive: Bool { readingFocus || fullScreen }
    var showsHeader: Bool { !immersive }

    mutating func resetReadingFocus() { readingFocus = false }

    /// Only the trusted main application document can change native chrome.
    static func readingFocusMessage(body: Any, mainFrame: Bool, url: URL?,
                                    originProtocol: String, originHost: String, originPort: Int,
                                    policy: OriginPolicy) -> Bool? {
        guard mainFrame, let url, policy.isLocal(url),
              originProtocol == "http", originHost == "127.0.0.1", originPort == policy.port,
              let object = body as? [String: Any], let value = object["focused"] as? NSNumber,
              CFGetTypeID(value) == CFBooleanGetTypeID() else { return nil }
        return value.boolValue
    }

    @MainActor func apply(to window: NSWindow) {
        window.titleVisibility = immersive ? .hidden : .visible
        window.titlebarAppearsTransparent = immersive
        window.titlebarSeparatorStyle = immersive ? .none : .automatic
        if immersive && !window.styleMask.contains(.fullSizeContentView) { window.styleMask.insert(.fullSizeContentView) }
        else if !immersive && window.styleMask.contains(.fullSizeContentView) { window.styleMask.remove(.fullSizeContentView) }
        // Full-screen window controls remain managed by AppKit at the top edge.
        for button in [NSWindow.ButtonType.closeButton, .miniaturizeButton, .zoomButton] {
            window.standardWindowButton(button)?.isHidden = readingFocus && !fullScreen
        }
        window.isMovableByWindowBackground = readingFocus && !fullScreen
    }

    /// Remove app titlebar insets while retaining any physical screen obstruction.
    @MainActor static func topObstruction(in window: NSWindow) -> CGFloat {
        guard let screen = window.screen else { return 0 }
        let obstruction = screen.safeAreaInsets.top
        return min(obstruction, max(0, window.frame.maxY - (screen.frame.maxY - obstruction)))
    }
}
