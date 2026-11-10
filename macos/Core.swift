import Foundation
import Security
import Darwin

enum AppError: LocalizedError {
    case message(String)
    var errorDescription: String? { if case .message(let message) = self { return message }; return nil }
}

enum JSONValue: Codable, Equatable {
    case string(String), number(Double), bool(Bool), object([String: JSONValue]), array([JSONValue]), null
    init(from decoder: Decoder) throws {
        let value = try decoder.singleValueContainer()
        if value.decodeNil() { self = .null }
        else if let v = try? value.decode(Bool.self) { self = .bool(v) }
        else if let v = try? value.decode(Double.self) { self = .number(v) }
        else if let v = try? value.decode(String.self) { self = .string(v) }
        else if let v = try? value.decode([String: JSONValue].self) { self = .object(v) }
        else { self = .array(try value.decode([JSONValue].self)) }
    }
    func encode(to encoder: Encoder) throws {
        var c = encoder.singleValueContainer()
        switch self {
        case .string(let v): try c.encode(v)
        case .number(let v): try c.encode(v)
        case .bool(let v): try c.encode(v)
        case .object(let v): try c.encode(v)
        case .array(let v): try c.encode(v)
        case .null: try c.encodeNil()
        }
    }
    var text: String {
        switch self {
        case .string(let s): return s
        case .null: return ""
        case .bool(let b): return b ? "true" : "false"
        case .number(let n): return n.rounded() == n ? String(format: "%.0f", n) : String(n)
        default: return String(data: (try? JSONEncoder().encode(self)) ?? Data(), encoding: .utf8) ?? ""
        }
    }
    var boolean: Bool { self == .bool(true) }
}

struct SettingField: Decodable, Identifiable {
    let id: String
    let label: String
    let group: String
    let secret: Bool
    let kind: String
    let choices: [String]
    let `default`: JSONValue
    let help: String
}

struct Preferences: Codable {
    var version = 1
    var settings: [String: JSONValue] = [:]
    var manageSpeech = true
}

protocol SecretVault {
    func read() throws -> Data?
    func write(_ data: Data?) throws
}

final class KeychainVault: SecretVault {
    let account: String
    init(account: String) { self.account = account }
    private var query: [String: Any] {
        [kSecClass as String: kSecClassGenericPassword,
         kSecAttrService as String: "com.personal-assistant.desktop",
         kSecAttrAccount as String: account]
    }
    func read() throws -> Data? {
        var q = query
        q[kSecReturnData as String] = true
        q[kSecMatchLimit as String] = kSecMatchLimitOne
        var item: CFTypeRef?
        let status = SecItemCopyMatching(q as CFDictionary, &item)
        if status == errSecItemNotFound { return nil }
        guard status == errSecSuccess else { throw AppError.message("Cannot read keys from Keychain (\(status)). Unlock your login Keychain and try again.") }
        return item as? Data
    }
    func write(_ data: Data?) throws {
        guard let data else {
            let status = SecItemDelete(query as CFDictionary)
            guard status == errSecSuccess || status == errSecItemNotFound else { throw AppError.message("Cannot remove keys from Keychain (\(status)).") }
            return
        }
        let status = SecItemUpdate(query as CFDictionary, [kSecValueData as String: data] as CFDictionary)
        if status == errSecItemNotFound {
            var q = query
            q[kSecValueData as String] = data
            q[kSecAttrAccessible as String] = kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly
            let added = SecItemAdd(q as CFDictionary, nil)
            guard added == errSecSuccess else { throw AppError.message("Cannot save keys in Keychain (\(added)).") }
        } else if status != errSecSuccess {
            throw AppError.message("Cannot update keys in Keychain (\(status)).")
        }
    }
}

final class ConfigurationStore {
    let root: URL
    let vault: SecretVault
    let secretNames: Set<String>
    init(root: URL, vault: SecretVault, secretNames: Set<String>) {
        self.root = root; self.vault = vault; self.secretNames = secretNames
    }
    func load() throws -> Preferences {
        let path = root.appendingPathComponent("settings.json")
        var preferences = FileManager.default.fileExists(atPath: path.path)
            ? try JSONDecoder().decode(Preferences.self, from: Data(contentsOf: path)) : Preferences()
        if let data = try vault.read() {
            let secrets = try JSONDecoder().decode([String: JSONValue].self, from: data)
            preferences.settings.merge(secrets.filter { secretNames.contains($0.key) }) { _, new in new }
        }
        return preferences
    }
    func save(_ preferences: Preferences) throws {
        let fm = FileManager.default
        try fm.createDirectory(at: root, withIntermediateDirectories: true,
                               attributes: [.posixPermissions: 0o700])
        var plain = preferences
        plain.settings = preferences.settings.filter { !secretNames.contains($0.key) }
        let secrets = preferences.settings.filter { secretNames.contains($0.key) && $0.value != .null && $0.value != .string("") }
        let previous = try vault.read()
        let staging = root.appendingPathComponent(".settings-\(UUID().uuidString).json")
        defer { try? fm.removeItem(at: staging) }
        try JSONEncoder().encode(plain).write(to: staging, options: .atomic)
        try fm.setAttributes([.posixPermissions: 0o600], ofItemAtPath: staging.path)
        try vault.write(secrets.isEmpty ? nil : JSONEncoder().encode(secrets))
        do {
            let destination = root.appendingPathComponent("settings.json")
            guard Darwin.rename(staging.path, destination.path) == 0 else {
                throw AppError.message("Cannot save settings to Application Support. Check its permissions.")
            }
        } catch {
            do { try vault.write(previous) }
            catch { throw AppError.message("Settings could not be saved or keys restored. Keep this window open and retry saving.") }
            throw error
        }
    }
}

struct OriginPolicy {
    let port: Int
    func isLocal(_ url: URL) -> Bool {
        url.scheme == "http" && url.host == "127.0.0.1" && (url.port ?? 80) == port && url.user == nil
    }
    func canOpenExternally(_ url: URL) -> Bool {
        ["http", "https", "mailto"].contains(url.scheme?.lowercased() ?? "")
    }
    func canDownloadBlob(_ url: URL, source: URL, mainFrame: Bool) -> Bool {
        guard mainFrame, isLocal(source), url.scheme == "blob",
              let inner = URL(string: String(url.absoluteString.dropFirst(5))) else { return false }
        return isLocal(inner)
    }
}

@MainActor final class StopCoordinator {
    private var task: Task<Void, Never>?
    func run(_ operation: @escaping @MainActor () async -> Void) async {
        if let task { await task.value; return }
        let next = Task { await operation() }
        task = next
        await next.value
        task = nil
    }
}

final class InstanceLock {
    private let descriptor: Int32
    init(path: URL) throws {
        try FileManager.default.createDirectory(at: path.deletingLastPathComponent(), withIntermediateDirectories: true)
        descriptor = Darwin.open(path.path, O_CREAT | O_RDWR, 0o600)
        guard descriptor >= 0 else { throw AppError.message("Cannot create application lock.") }
        guard flock(descriptor, LOCK_EX | LOCK_NB) == 0 else {
            Darwin.close(descriptor)
            throw AppError.message("Assistant is already running.")
        }
        _ = fcntl(descriptor, F_SETFD, FD_CLOEXEC)
    }
    deinit { flock(descriptor, LOCK_UN); Darwin.close(descriptor) }
}

func portIsFree(_ port: Int) -> Bool {
    guard (1...65535).contains(port) else { return false }
    let fd = socket(AF_INET, SOCK_STREAM, 0)
    guard fd >= 0 else { return false }
    defer { Darwin.close(fd) }
    var reuse: Int32 = 1
    setsockopt(fd, SOL_SOCKET, SO_REUSEADDR, &reuse, socklen_t(MemoryLayout<Int32>.size))
    var address = sockaddr_in()
    address.sin_len = UInt8(MemoryLayout<sockaddr_in>.size)
    address.sin_family = sa_family_t(AF_INET)
    address.sin_port = UInt16(port).bigEndian
    address.sin_addr.s_addr = inet_addr("127.0.0.1")
    return withUnsafePointer(to: &address) { pointer in
        pointer.withMemoryRebound(to: sockaddr.self, capacity: 1) {
            Darwin.bind(fd, $0, socklen_t(MemoryLayout<sockaddr_in>.size)) == 0
        }
    }
}

struct Runtime {
    let resources: URL
    let support: URL
    var python: URL { resources.appendingPathComponent("python/bin/python3") }
    /// Development mode: a source checkout run in place of the copy inside the app. The support
    /// folder's dev-source.txt holds its path (scripts/mac_dev_mode.sh writes it). It counts
    /// only while it still has src/assistant, so a moved checkout falls back to the bundled copy.
    var checkout: URL? {
        guard let text = try? String(contentsOf: support.appendingPathComponent("dev-source.txt"), encoding: .utf8) else { return nil }
        let path = text.trimmingCharacters(in: .whitespacesAndNewlines)
        if path.isEmpty { return nil }
        let url = URL(fileURLWithPath: (path as NSString).expandingTildeInPath)
        let marker = url.appendingPathComponent("src/assistant/__init__.py").path
        return FileManager.default.fileExists(atPath: marker) ? url : nil
    }
    /// The folder the backend runs from: the checkout in development mode, else the bundled app copy.
    var appRoot: URL { checkout ?? resources.appendingPathComponent("app") }
    func environment(speech: Bool = false) -> [String: String] {
        let home = FileManager.default.homeDirectoryForCurrentUser.path
        let app = appRoot.appendingPathComponent("src").path
        let backend = resources.appendingPathComponent("backend-site").path
        let speechPath = resources.appendingPathComponent("speech-site").path
        return ["HOME": home, "PATH": resources.appendingPathComponent("bin").path + ":/usr/bin:/bin:/usr/sbin:/sbin", "LANG": "en_US.UTF-8",
                "TMPDIR": NSTemporaryDirectory(), "PYTHONHOME": resources.appendingPathComponent("python").path,
                "PYTHONPATH": speech ? "\(app):\(speechPath):\(backend)" : "\(app):\(backend)",
                "PYTHONNOUSERSITE": "1", "PYTHONDONTWRITEBYTECODE": "1",
                "HF_HOME": home + "/.cache/huggingface", "TOKENIZERS_PARALLELISM": "false"]
    }
    func tool(_ action: String, input: Data) async throws -> Data {
        try await withCheckedThrowingContinuation { continuation in
            DispatchQueue.global(qos: .userInitiated).async {
                do {
                    let process = Process(), incoming = Pipe(), outgoing = Pipe(), errors = Pipe()
                    process.executableURL = python
                    process.arguments = ["-m", "assistant.desktop", action]
                    process.environment = environment()
                    process.currentDirectoryURL = appRoot
                    process.standardInput = incoming; process.standardOutput = outgoing; process.standardError = errors
                    try process.run()
                    try incoming.fileHandleForWriting.write(contentsOf: input)
                    try incoming.fileHandleForWriting.close()
                    let result = outgoing.fileHandleForReading.readDataToEndOfFile()
                    process.waitUntilExit()
                    guard process.terminationStatus == 0 else {
                        let object = try? JSONDecoder().decode([String: JSONValue].self, from: result)
                        throw AppError.message(object?["error"]?.text ?? "Could not read or validate settings. Check the bundled runtime.")
                    }
                    continuation.resume(returning: result)
                } catch { continuation.resume(throwing: error) }
            }
        }
    }
}

final class OwnedService {
    let process: Process
    let log: FileHandle
    init(runtime: Runtime, kind: String, payload: Data, onExit: @escaping (Int32) -> Void) throws {
        process = Process()
        let folder = runtime.support.appendingPathComponent("Logs")
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        let path = folder.appendingPathComponent("\(kind).log")
        if !FileManager.default.fileExists(atPath: path.path) { FileManager.default.createFile(atPath: path.path, contents: nil, attributes: [.posixPermissions: 0o600]) }
        log = try FileHandle(forWritingTo: path)
        try log.seekToEnd()
        let input = Pipe()
        process.executableURL = runtime.python
        process.arguments = ["-m", "assistant.desktop", "supervise", kind]
        process.environment = runtime.environment(speech: kind == "speech")
        process.currentDirectoryURL = runtime.appRoot
        process.standardInput = input
        process.standardOutput = log; process.standardError = log
        process.terminationHandler = { process in onExit(process.terminationStatus) }
        try process.run()
        try input.fileHandleForWriting.write(contentsOf: payload)
        try input.fileHandleForWriting.close()
    }
    func stop() async {
        process.terminationHandler = nil
        if process.isRunning { process.terminate() }
        await withCheckedContinuation { continuation in
            DispatchQueue.global().async { [process] in
                process.waitUntilExit()
                continuation.resume()
            }
        }
        try? log.close()
    }
}
