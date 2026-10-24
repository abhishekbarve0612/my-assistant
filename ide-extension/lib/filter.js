// @ts-check
// Which files of the linked folder may be sent. The app checks again on arrival
// (src/assistant/ide/files.py); this list must stay the same as NEVER there.
"use strict";

const MAX_FILE_BYTES = 200_000;
const MAX_FILES = 500;

const NEVER = [
  ".env", ".env.*", "*.pem", "*.key", "*.p12", "*.pfx", "*.keystore", "*.jks", "id_rsa*",
  "id_ed25519*", "*.sqlite3", "*.db", ".git", ".hg", ".svn", "node_modules", ".venv", "venv",
  "__pycache__", "build", "dist", "out", "target", ".gradle", ".idea", ".vscode", ".DS_Store",
  "*.class", "*.jar", "*.pyc", "*.o", "*.so", "*.dylib", "*.exe", "*.png", "*.jpg", "*.jpeg",
  "*.gif", "*.pdf", "*.zip", "*.lock", "package-lock.json", "credentials*", "secrets*",
];

/** A glob (with * and ?) as a regular expression over one whole string, like fnmatch. */
function globRegex(pattern) {
  let out = "";
  for (const ch of pattern) {
    if (ch === "*") out += ".*";
    else if (ch === "?") out += ".";
    else out += ch.replace(/[.+^${}()|[\]\\]/g, "\\$&");
  }
  return new RegExp(`^${out}$`);
}

const cache = new Map();
function matches(text, pattern) {
  let re = cache.get(pattern);
  if (!re) {
    re = globRegex(pattern);
    cache.set(pattern, re);
  }
  return re.test(text);
}

/** A relative path with forward slashes, or null when it would leave the folder. */
function cleanPath(path) {
  if (typeof path !== "string" || !path.trim() || path.length > 400) return null;
  const parts = path.trim().replace(/\\/g, "/").split("/").filter((p) => p && p !== ".");
  if (!parts.length || parts.includes("..")) return null;
  if (path.startsWith("/") || path.startsWith("~") || parts[0].includes(":")) return null;
  return parts.join("/");
}

/** True when the path (and so the file) must never be sent. Same rule as the app's. */
function excluded(path, extra = []) {
  const parts = path.split("/");
  for (const raw of [...NEVER, ...extra]) {
    const pattern = raw.replace(/\/+$/, "");
    if (!pattern) continue;
    if (matches(path, pattern) || parts.some((p) => matches(p, pattern))) return true;
  }
  return false;
}

/** Simple .gitignore lines as extra patterns: comments, negations and anchors are dropped
 * to their plain form, which errs on the side of not sending a file. */
function gitignorePatterns(text) {
  return String(text || "")
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter((line) => line && !line.startsWith("#") && !line.startsWith("!"))
    .map((line) => line.replace(/^\//, "").replace(/\/\*\*$/, "").replace(/^\*\*\//, ""))
    .filter(Boolean)
    .slice(0, 200);
}

/** Text a file can be sent as, or null for binaries and files that are too big. */
function textOf(bytes) {
  if (!bytes || bytes.length > MAX_FILE_BYTES) return null;
  const head = bytes.subarray(0, 8000);
  if (head.includes(0)) return null;
  try {
    return new TextDecoder("utf-8", { fatal: true }).decode(bytes);
  } catch {
    return null;
  }
}

module.exports = { NEVER, MAX_FILE_BYTES, MAX_FILES, cleanPath, excluded, gitignorePatterns, textOf };
