import Foundation

@main struct WindowChromeTests {
    static func main() {
        var chrome = WindowChromeState()
        precondition(chrome.showsHeader && !chrome.immersive)
        chrome.readingFocus = true
        precondition(!chrome.showsHeader && chrome.immersive)
        chrome.fullScreen = true
        chrome.resetReadingFocus()
        precondition(!chrome.showsHeader && chrome.immersive, "leaving reading Focus exposed the header in full screen")
        chrome.fullScreen = false
        precondition(chrome.showsHeader && !chrome.immersive, "windowed header did not return")
        chrome.readingFocus = true
        chrome.fullScreen = true
        chrome.fullScreen = false
        precondition(!chrome.showsHeader, "leaving full screen exited reading Focus")
        chrome.resetReadingFocus()
        precondition(chrome.showsHeader)

        let policy = OriginPolicy(port: 8123)
        let local = URL(string: "http://127.0.0.1:8123/workspaces/one")!
        func decode(_ body: Any, mainFrame: Bool = true, url: URL? = local,
                    scheme: String = "http", host: String = "127.0.0.1", port: Int = 8123) -> Bool? {
            WindowChromeState.readingFocusMessage(body: body, mainFrame: mainFrame, url: url,
                originProtocol: scheme, originHost: host, originPort: port, policy: policy)
        }
        precondition(decode(["focused": true]) == true)
        precondition(decode(["focused": false]) == false)
        for body: Any in [NSNull(), "true", true, ["focused": "true"], ["focused": 1], ["focused": 0], [:]] {
            precondition(decode(body) == nil, "malformed reading state accepted")
        }
        precondition(decode(["focused": true], mainFrame: false) == nil)
        precondition(decode(["focused": true], url: nil) == nil)
        for wrong in ["https://example.com/", "http://127.0.0.1:8000/", "http://localhost:8123/", "file:///tmp/page.html", "http://user@127.0.0.1:8123/"] {
            precondition(decode(["focused": true], url: URL(string: wrong)) == nil)
        }
        precondition(decode(["focused": true], scheme: "https") == nil)
        precondition(decode(["focused": true], host: "example.com") == nil)
        precondition(decode(["focused": true], port: 8000) == nil)
        print("Reading Focus/full-screen enter/exit/reset and trusted bridge tests passed")
    }
}
