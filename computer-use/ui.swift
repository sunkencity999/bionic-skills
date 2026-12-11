// ui - see and operate Mac apps from the command line, for a text-only agent.
//
// Reads the screen as text (accessibility tree, or OCR as a fallback), gives every
// element a short ref, and clicks/types by ref. Safety rules are enforced here, not
// in the prompt: protected apps, password fields, a STOP file, and an action log.
//
// Build:  swiftc -O -o ui ui.swift      (or run build.sh)
// Data:   ~/bionic-memory/computer-use/  (override the parent with BIONIC_MEMORY_DIR)

import Cocoa
import ApplicationServices
import Vision

// MARK: - exit codes
let EX_USAGE: Int32 = 1, EX_BLOCKED: Int32 = 2, EX_STALE: Int32 = 3, EX_PERM: Int32 = 4, EX_STOP: Int32 = 5

func out(_ s: String) { print(s) }
func err(_ s: String) { FileHandle.standardError.write((s + "\n").data(using: .utf8)!) }
func die(_ s: String, _ code: Int32 = EX_USAGE) -> Never { err(s); exit(code) }

// MARK: - state folder
let stateDir: String = {
    let base = ProcessInfo.processInfo.environment["BIONIC_MEMORY_DIR"] ?? (NSHomeDirectory() + "/bionic-memory")
    let d = base + "/computer-use"
    try? FileManager.default.createDirectory(atPath: d, withIntermediateDirectories: true)
    return d
}()
let refsPath = stateDir + "/refs.json"
let logPath = stateDir + "/actions.log"
let stopPath = stateDir + "/STOP"
let configPath = stateDir + "/config.json"

func logAction(_ s: String) {
    let f = ISO8601DateFormatter(); f.formatOptions = [.withInternetDateTime]; f.timeZone = TimeZone.current
    let line = f.string(from: Date()) + " " + s + "\n"
    if let h = FileHandle(forWritingAtPath: logPath) {
        h.seekToEndOfFile(); h.write(line.data(using: .utf8)!); h.closeFile()
    } else {
        try? line.write(toFile: logPath, atomically: true, encoding: .utf8)
    }
}

// MARK: - protected apps
// Never operated at all (no click, type, key, menu, set). Reading the screen is still allowed
// unless the app is also in secretApps.
let blockedExact: [String: String] = [
    "ai.elementlabs.bionic": "Bionic itself (the agent must not click its own approval prompts)",
    "ai.elementlabs.lmstudio": "LM Studio",
    "com.apple.systempreferences": "System Settings (use shell commands, which are reviewed, or ask the user)",
    "com.apple.keychainaccess": "Keychain Access",
    "com.apple.Passwords": "Passwords",
    "com.apple.loginwindow": "the login window",
    "com.apple.UserNotificationCenter": "a macOS permission prompt",
    "com.apple.accessibility.universalAccessAuthWarn": "a macOS permission prompt",
    "com.apple.CoreServicesUIAgent": "a macOS security prompt",
    "com.apple.Terminal": "a terminal (run commands with shell_command so they are reviewed)",
    "com.googlecode.iterm2": "a terminal (run commands with shell_command so they are reviewed)",
    "dev.warp.Warp-Stable": "a terminal (run commands with shell_command so they are reviewed)",
    "net.kovidgoyal.kitty": "a terminal (run commands with shell_command so they are reviewed)",
    "com.mitchellh.ghostty": "a terminal (run commands with shell_command so they are reviewed)",
    "io.alacritty": "a terminal (run commands with shell_command so they are reviewed)",
    "org.alacritty": "a terminal (run commands with shell_command so they are reviewed)",
    "com.github.wez.wezterm": "a terminal (run commands with shell_command so they are reviewed)",
]
let blockedPrefixes: [(String, String)] = [
    ("com.apple.SecurityAgent", "a macOS password prompt"),
    ("com.apple.LocalAuthentication", "a macOS authentication prompt"),
    ("com.apple.AuthenticationServices", "a macOS sign-in prompt"),
    ("com.1password", "a password manager"),
    ("com.agilebits", "a password manager"),
    ("com.bitwarden", "a password manager"),
    ("com.lastpass", "a password manager"),
    ("com.dashlane", "a password manager"),
    ("org.keepassxc", "a password manager"),
]
// Not read either: their windows show secrets.
let secretExact: Set<String> = ["com.apple.keychainaccess", "com.apple.Passwords"]
let secretPrefixes = ["com.1password", "com.agilebits", "com.bitwarden", "com.lastpass", "com.dashlane", "org.keepassxc"]

/// Extra blocked bundle ids from config.json: {"blocked_apps": ["com.example.app"]}. The file can only add.
let userBlocked: Set<String> = {
    guard let d = FileManager.default.contents(atPath: configPath),
          let j = try? JSONSerialization.jsonObject(with: d) as? [String: Any],
          let a = j["blocked_apps"] as? [String] else { return [] }
    return Set(a)
}()

func blockReason(_ bundle: String?) -> String? {
    guard let b = bundle else { return nil }
    if let r = blockedExact[b] { return r }
    for (p, r) in blockedPrefixes where b.hasPrefix(p) { return r }
    if userBlocked.contains(b) { return "an app the user listed in config.json" }
    return nil
}
func isSecretApp(_ bundle: String?) -> Bool {
    guard let b = bundle else { return false }
    return secretExact.contains(b) || secretPrefixes.contains { b.hasPrefix($0) }
}

// MARK: - permissions
func needAX() {
    if !AXIsProcessTrusted() {
        die("""
        BLOCKED: macOS Accessibility permission is not granted to the app running this command.
        Ask the user to open System Settings > Privacy & Security > Accessibility and switch on Bionic
        (run `ui check --prompt` once so Bionic appears in that list). You cannot grant this yourself.
        """, EX_PERM)
    }
}
func needScreen() {
    if !CGPreflightScreenCaptureAccess() {
        die("""
        BLOCKED: macOS Screen Recording permission is not granted to the app running this command.
        Ask the user to open System Settings > Privacy & Security > Screen & System Audio Recording and
        switch on Bionic, then restart Bionic. You cannot grant this yourself. `see`, `click`, `type`
        and `menu` work without it; only `read` and `shot` need it.
        """, EX_PERM)
    }
}
func needNotStopped() {
    if FileManager.default.fileExists(atPath: stopPath) {
        die("STOPPED: the user has paused computer use (file \(stopPath) exists). Do not remove it. Tell the user and wait.", EX_STOP)
    }
}

// MARK: - AX helpers
func axAttr(_ el: AXUIElement, _ name: String) -> AnyObject? {
    var v: CFTypeRef?
    return AXUIElementCopyAttributeValue(el, name as CFString, &v) == .success ? v : nil
}
func axStr(_ el: AXUIElement, _ name: String) -> String? { axAttr(el, name) as? String }
func axEl(_ el: AXUIElement, _ name: String) -> AXUIElement? {
    guard let v = axAttr(el, name), CFGetTypeID(v) == AXUIElementGetTypeID() else { return nil }
    return (v as! AXUIElement)
}
func axEls(_ el: AXUIElement, _ name: String) -> [AXUIElement] {
    guard let v = axAttr(el, name), CFGetTypeID(v) == CFArrayGetTypeID() else { return [] }
    return (v as! [AnyObject]).filter { CFGetTypeID($0) == AXUIElementGetTypeID() }.map { $0 as! AXUIElement }
}
func axPoint(_ v: AnyObject?) -> CGPoint? {
    guard let v = v, CFGetTypeID(v) == AXValueGetTypeID() else { return nil }
    let a = v as! AXValue
    guard AXValueGetType(a) == .cgPoint else { return nil }
    var p = CGPoint.zero; AXValueGetValue(a, .cgPoint, &p); return p
}
func axSize(_ v: AnyObject?) -> CGSize? {
    guard let v = v, CFGetTypeID(v) == AXValueGetTypeID() else { return nil }
    let a = v as! AXValue
    guard AXValueGetType(a) == .cgSize else { return nil }
    var s = CGSize.zero; AXValueGetValue(a, .cgSize, &s); return s
}
func axFrame(_ el: AXUIElement) -> CGRect? {
    guard let p = axPoint(axAttr(el, kAXPositionAttribute)), let s = axSize(axAttr(el, kAXSizeAttribute)) else { return nil }
    return CGRect(origin: p, size: s)
}
func axPid(_ el: AXUIElement) -> pid_t { var p: pid_t = 0; AXUIElementGetPid(el, &p); return p }

struct Info {
    var role = "", subrole = "", title = "", desc = "", placeholder = ""
    var value: AnyObject? = nil
    var enabled = true, focused = false
    var frame: CGRect? = nil
    var children: [AXUIElement] = []
}
let batchAttrs: [String] = [kAXRoleAttribute, kAXSubroleAttribute, kAXTitleAttribute, kAXDescriptionAttribute,
                            kAXValueAttribute, kAXPlaceholderValueAttribute, kAXEnabledAttribute, kAXFocusedAttribute,
                            kAXPositionAttribute, kAXSizeAttribute, kAXChildrenAttribute]
func info(_ el: AXUIElement) -> Info {
    var i = Info()
    var vals: CFArray?
    guard AXUIElementCopyMultipleAttributeValues(el, batchAttrs as CFArray, AXCopyMultipleAttributeOptions(rawValue: 0), &vals) == .success,
          let a = vals as? [AnyObject], a.count == batchAttrs.count else { return i }
    i.role = a[0] as? String ?? ""
    i.subrole = a[1] as? String ?? ""
    i.title = a[2] as? String ?? ""
    i.desc = a[3] as? String ?? ""
    if !(CFGetTypeID(a[4]) == AXValueGetTypeID()) { i.value = a[4] }
    i.placeholder = a[5] as? String ?? ""
    if let n = a[6] as? NSNumber { i.enabled = n.boolValue }
    if let n = a[7] as? NSNumber { i.focused = n.boolValue }
    if let p = axPoint(a[8]), let s = axSize(a[9]) { i.frame = CGRect(origin: p, size: s) }
    if CFGetTypeID(a[10]) == CFArrayGetTypeID() {
        i.children = (a[10] as! [AnyObject]).filter { CFGetTypeID($0) == AXUIElementGetTypeID() }.map { $0 as! AXUIElement }
    }
    return i
}

func clean(_ s: String, _ max: Int = 80) -> String {
    let parts = s.split(whereSeparator: { $0 == "\n" || $0 == "\r" || $0 == "\t" || $0 == " " })
    let j = parts.joined(separator: " ")
    return j.count > max ? String(j.prefix(max - 1)) + "…" : j
}

let roleNames: [String: String] = [
    "AXButton": "button", "AXLink": "link", "AXTextField": "textfield", "AXTextArea": "textarea",
    "AXStaticText": "text", "AXCheckBox": "checkbox", "AXRadioButton": "radio", "AXPopUpButton": "popup",
    "AXMenuButton": "menubutton", "AXComboBox": "combobox", "AXSlider": "slider", "AXImage": "image",
    "AXHeading": "heading", "AXMenuItem": "menuitem", "AXDisclosureTriangle": "disclosure",
    "AXIncrementor": "stepper", "AXColorWell": "colorwell", "AXMenuBarItem": "menu",
]
let interactive: Set<String> = ["AXButton", "AXLink", "AXTextField", "AXTextArea", "AXCheckBox", "AXRadioButton",
                                "AXPopUpButton", "AXMenuButton", "AXComboBox", "AXSlider", "AXMenuItem",
                                "AXDisclosureTriangle", "AXIncrementor", "AXColorWell"]
let textRoles: Set<String> = ["AXStaticText", "AXHeading"]

let windowButtons: [String: String] = ["AXCloseButton": "close window", "AXMinimizeButton": "minimize window",
                                       "AXZoomButton": "zoom window", "AXFullScreenButton": "full screen"]

func isSecure(_ i: Info) -> Bool { i.subrole == "AXSecureTextField" || i.role == "AXSecureTextField" }

func roleName(_ i: Info) -> String {
    if isSecure(i) { return "passwordfield" }
    if i.subrole == "AXSearchField" { return "searchfield" }
    if i.subrole == "AXSwitch" || i.subrole == "AXToggle" { return "switch" }
    if i.subrole == "AXTabButton" { return "tab" }
    if let n = roleNames[i.role] { return n }
    return i.role.hasPrefix("AX") ? String(i.role.dropFirst(2)).lowercased() : i.role.lowercased()
}
func labelOf(_ i: Info) -> String {
    if textRoles.contains(i.role) {
        if let v = i.value as? String, !v.isEmpty { return clean(v) }
        return clean(i.title.isEmpty ? i.desc : i.title)
    }
    if !i.title.isEmpty { return clean(i.title) }
    if !i.desc.isEmpty { return clean(i.desc) }
    if let w = windowButtons[i.subrole] { return w }
    if !i.placeholder.isEmpty { return clean(i.placeholder) }
    if i.role == "AXLink" || i.role == "AXMenuItem", let v = i.value as? String, !v.isEmpty { return clean(v) }
    return ""
}
func extraOf(_ i: Info) -> String {
    var parts: [String] = []
    if isSecure(i) {
        parts.append("value hidden")
    } else if ["AXTextField", "AXTextArea", "AXComboBox", "AXPopUpButton"].contains(i.role) {
        if let v = i.value as? String, !v.isEmpty { parts.append("value=\"\(clean(v, 60))\"") }
        else if i.role != "AXPopUpButton" { parts.append("empty") }
    } else if ["AXCheckBox", "AXRadioButton"].contains(i.role) {
        if let n = i.value as? NSNumber { parts.append(n.intValue != 0 ? "on" : "off") }
    } else if i.role == "AXSlider", let n = i.value as? NSNumber {
        parts.append("value=\(n)")
    }
    if !i.enabled { parts.append("disabled") }
    if i.focused { parts.append("focused") }
    return parts.isEmpty ? "" : " (" + parts.joined(separator: ", ") + ")"
}

struct Node {
    var ref = "", role = "", label = "", extra = ""
    var x = 0, y = 0, w = 0, h = 0
}

final class Walker {
    var nodes: [Node] = []
    var visited = 0
    var truncated = false
    let deadline = Date().addingTimeInterval(8)
    let showAll: Bool
    init(showAll: Bool) { self.showAll = showAll }

    func walk(_ el: AXUIElement, clip: CGRect, parentLabel: String, depth: Int) {
        if depth > 60 { return }
        if visited >= 6000 || Date() > deadline { truncated = true; return }
        visited += 1
        let i = info(el)
        if i.role == "AXMenuBar" { return }
        var myClip = clip
        if let f = i.frame, ["AXScrollArea", "AXWindow", "AXSheet", "AXWebArea"].contains(i.role) {
            let c = clip.intersection(f)
            if !c.isNull { myClip = c }
        }
        var label = parentLabel
        let isInteractive = interactive.contains(i.role)
        let isText = textRoles.contains(i.role)
        let isImage = showAll && i.role == "AXImage"   // icons are noise unless asked for
        if isInteractive || isText || isImage, let f = i.frame, f.width > 0, f.height > 0 {
            let center = CGPoint(x: f.midX, y: f.midY)
            let visible = showAll || myClip.contains(center)
            var l = labelOf(i)
            if l.isEmpty && isInteractive {
                // borrow a label from a direct child (a button that wraps a text or an image)
                for c in i.children.prefix(6) {
                    let ci = info(c)
                    let cl = labelOf(ci)
                    if !cl.isEmpty { l = cl; break }
                }
            }
            let duplicate = isText && l == parentLabel
            let emit = visible && !duplicate && (isInteractive || !l.isEmpty)
            if emit {
                var n = Node()
                n.role = roleName(i); n.label = l; n.extra = extraOf(i)
                n.x = Int(center.x); n.y = Int(center.y); n.w = Int(f.width); n.h = Int(f.height)
                nodes.append(n)
            }
            if isInteractive && !l.isEmpty { label = l }
        }
        // a text field or text area's children repeat its own text: skip them
        if ["AXTextField", "AXTextArea", "AXComboBox"].contains(i.role) { return }
        var kids = i.children
        if i.role == "AXTable" || i.role == "AXOutline" {
            let rows = axEls(el, kAXVisibleRowsAttribute)
            if !rows.isEmpty {
                kids = rows
                if let h = axEl(el, kAXHeaderAttribute) { kids.insert(h, at: 0) }
            }
        } else if kids.count > 120 {
            let vis = axEls(el, kAXVisibleChildrenAttribute)
            if !vis.isEmpty { kids = vis }
        }
        for c in kids { walk(c, clip: myClip, parentLabel: label, depth: depth + 1) }
    }
}

// MARK: - apps and windows
func guiApps() -> [NSRunningApplication] {
    NSWorkspace.shared.runningApplications.filter { $0.activationPolicy == .regular }
}
func frontApp() -> NSRunningApplication? { NSWorkspace.shared.frontmostApplication }
func findApp(_ name: String) -> NSRunningApplication? {
    let q = name.lowercased()
    let apps = guiApps()
    if let a = apps.first(where: { ($0.localizedName ?? "").lowercased() == q || ($0.bundleIdentifier ?? "").lowercased() == q }) { return a }
    let pre = apps.filter { ($0.localizedName ?? "").lowercased().hasPrefix(q) }
    if pre.count == 1 { return pre[0] }
    let con = apps.filter { ($0.localizedName ?? "").lowercased().contains(q) }
    if con.count == 1 { return con[0] }
    return nil
}
func appDesc(_ a: NSRunningApplication?) -> String {
    guard let a = a else { return "unknown app" }
    return "\(a.localizedName ?? "?") (\(a.bundleIdentifier ?? "no bundle id"))"
}
func appElement(_ a: NSRunningApplication) -> AXUIElement {
    let e = AXUIElementCreateApplication(a.processIdentifier)
    AXUIElementSetMessagingTimeout(e, 2.0)
    // Electron apps only build their accessibility tree when asked
    AXUIElementSetAttributeValue(e, "AXManualAccessibility" as CFString, kCFBooleanTrue)
    return e
}
func mainWindow(_ appEl: AXUIElement) -> AXUIElement? {
    if let w = axEl(appEl, kAXFocusedWindowAttribute) { return w }
    if let w = axEl(appEl, kAXMainWindowAttribute) { return w }
    return axEls(appEl, kAXWindowsAttribute).first
}
func frontWindowTitle() -> String {
    guard AXIsProcessTrusted(), let a = frontApp() else { return appDesc(frontApp()) }
    let e = AXUIElementCreateApplication(a.processIdentifier)
    AXUIElementSetMessagingTimeout(e, 1.0)
    let t = mainWindow(e).flatMap { axStr($0, kAXTitleAttribute) } ?? ""
    return "\(a.localizedName ?? "?")" + (t.isEmpty ? "" : " — window \"\(clean(t, 70))\"")
}
struct WinInfo { var id: CGWindowID; var bounds: CGRect; var pid: pid_t }
func windowList() -> [WinInfo] {
    guard let l = CGWindowListCopyWindowInfo([.optionOnScreenOnly, .excludeDesktopElements], kCGNullWindowID) as? [[String: Any]] else { return [] }
    var r: [WinInfo] = []
    for w in l {
        guard (w[kCGWindowLayer as String] as? Int) == 0,
              let pid = w[kCGWindowOwnerPID as String] as? Int,
              let num = w[kCGWindowNumber as String] as? Int,
              let bd = w[kCGWindowBounds as String] as? NSDictionary,
              let b = CGRect(dictionaryRepresentation: bd as CFDictionary), b.width > 60, b.height > 60 else { continue }
        r.append(WinInfo(id: CGWindowID(num), bounds: b, pid: pid_t(pid)))
    }
    return r
}
func targetApp(_ opts: [String: String]) -> NSRunningApplication {
    if let n = opts["app"] {
        guard let a = findApp(n) else { die("No running app matches \"\(n)\". Run `ui apps` to list them, or `ui focus \"\(n)\"` to open it.") }
        return a
    }
    guard let a = frontApp() else { die("Could not find the frontmost app.") }
    return a
}

// MARK: - refs
func saveRefs(kind: String, app: NSRunningApplication, window: String, nodes: [Node]) {
    var all: [String: Any] = [:]
    if let d = FileManager.default.contents(atPath: refsPath), let j = try? JSONSerialization.jsonObject(with: d) as? [String: Any] { all = j }
    var items: [String: Any] = [:]
    for n in nodes { items[n.ref] = ["role": n.role, "label": n.label, "x": n.x, "y": n.y] }
    all[kind] = ["time": Date().timeIntervalSince1970, "pid": Int(app.processIdentifier),
                 "app": app.localizedName ?? "", "window": window, "items": items]
    if let d = try? JSONSerialization.data(withJSONObject: all) { try? d.write(to: URL(fileURLWithPath: refsPath)) }
}
struct Target { var point: CGPoint; var desc: String; var pid: pid_t?; var role: String?; var label: String?; var age: Double? ; var kind: String }
func resolveTarget(_ s: String) -> Target {
    if let m = s.range(of: #"^\d+\s*,\s*\d+$"#, options: .regularExpression), m.lowerBound == s.startIndex {
        let p = s.split(separator: ",").map { Double($0.trimmingCharacters(in: .whitespaces))! }
        return Target(point: CGPoint(x: p[0], y: p[1]), desc: "point (\(Int(p[0])),\(Int(p[1])))", pid: nil, role: nil, label: nil, age: nil, kind: "point")
    }
    guard s.range(of: #"^[et]\d+$"#, options: .regularExpression) != nil else {
        die("Target must be a ref from `ui see` (e12), a ref from `ui read` (t7), or coordinates X,Y. Got \"\(s)\".")
    }
    let kind = s.hasPrefix("e") ? "ax" : "ocr"
    guard let d = FileManager.default.contents(atPath: refsPath),
          let j = try? JSONSerialization.jsonObject(with: d) as? [String: Any],
          let snap = j[kind] as? [String: Any], let items = snap["items"] as? [String: Any],
          let it = items[s] as? [String: Any] else {
        die("Unknown ref \(s). Refs come from the latest `ui \(kind == "ax" ? "see" : "read")`. Run it again and use a ref it prints.", EX_STALE)
    }
    let age = Date().timeIntervalSince1970 - (snap["time"] as? Double ?? 0)
    let x = it["x"] as? Int ?? 0, y = it["y"] as? Int ?? 0
    let role = it["role"] as? String ?? "", label = it["label"] as? String ?? ""
    return Target(point: CGPoint(x: x, y: y), desc: "\(role) \"\(label)\"", pid: pid_t(snap["pid"] as? Int ?? 0), role: role, label: label, age: age, kind: kind)
}

/// With --app NAME, an action only goes ahead when it would land in that app.
func expectApp(_ actual: NSRunningApplication?, verb: String) {
    guard let want = opts["app"] else { return }
    guard let w = findApp(want) else { die("No running app matches \"\(want)\". Run `ui apps`.", EX_STALE) }
    if actual?.processIdentifier != w.processIdentifier {
        die("WRONG APP: this \(verb) would land in \(actual?.localizedName ?? "another app"), not \(w.localizedName ?? want). Nothing was done. Run `ui focus \"\(w.localizedName ?? want)\"` and `ui see` again.", EX_STALE)
    }
}

/// The app that would receive a click at this point, and a check that a ref still points at the same element.
func checkPointTarget(_ t: Target, verb: String) -> NSRunningApplication? {
    let sys = AXUIElementCreateSystemWide()
    AXUIElementSetMessagingTimeout(sys, 1.5)
    var hit: AXUIElement?
    AXUIElementCopyElementAtPosition(sys, Float(t.point.x), Float(t.point.y), &hit)
    var owner: NSRunningApplication? = nil
    if let h = hit { owner = NSRunningApplication(processIdentifier: axPid(h)) }
    if owner == nil, let w = windowList().first(where: { $0.bounds.contains(t.point) }) {
        owner = NSRunningApplication(processIdentifier: w.pid)
    }
    if let r = blockReason(owner?.bundleIdentifier) {
        logAction("REFUSED \(verb) \(t.desc) app=\(owner?.localizedName ?? "?") reason=protected")
        die("BLOCKED: that point belongs to \(r). Computer use never operates it. Ask the user to do this step themselves.", EX_BLOCKED)
    }
    expectApp(owner, verb: verb)
    if t.kind != "point" {
        let samePid = owner != nil && t.pid != nil && owner!.processIdentifier == t.pid!
        if !samePid, let o = owner {
            die("COVERED: something from \(o.localizedName ?? "another app") is on top of \(t.desc) (a notification, a dialog or another window). Nothing was clicked. Run `ui \(t.kind == "ax" ? "see" : "read")` again, or wait a few seconds for it to go away.", EX_STALE)
        }
        var matched = false
        if t.kind == "ax", var cur = hit {
            for _ in 0..<7 {
                let i = info(cur)
                var l = labelOf(i)
                if l.isEmpty { for c in i.children.prefix(6) { let cl = labelOf(info(c)); if !cl.isEmpty { l = cl; break } } }
                if roleName(i) == t.role && l == t.label { matched = true; break }
                guard let p = axEl(cur, kAXParentAttribute) else { break }
                cur = p
            }
        }
        let fresh = (t.age ?? 999) <= 30
        if !(matched || (samePid && fresh)) {
            die("STALE: \(t.desc) is no longer at that place (the screen changed, or the snapshot is old). Run `ui \(t.kind == "ax" ? "see" : "read")` again and use a new ref.", EX_STALE)
        }
    }
    return owner
}

/// Checks for keyboard input: the frontmost app must not be protected and the focus must not be a password field.
func checkKeyboardTarget(verb: String) -> NSRunningApplication? {
    let a = frontApp()
    expectApp(a, verb: verb)
    if let r = blockReason(a?.bundleIdentifier) {
        logAction("REFUSED \(verb) app=\(a?.localizedName ?? "?") reason=protected")
        die("BLOCKED: the frontmost app is \(r). Computer use never operates it. Ask the user to do this step themselves.", EX_BLOCKED)
    }
    return a
}
func focusedIsSecure() -> Bool {
    let sys = AXUIElementCreateSystemWide()
    AXUIElementSetMessagingTimeout(sys, 1.0)
    guard let f = axEl(sys, kAXFocusedUIElementAttribute) else { return false }
    return isSecure(info(f))
}

// MARK: - input events
let evSrc = CGEventSource(stateID: .hidSystemState)
func post(_ e: CGEvent?) { e?.post(tap: .cghidEventTap) }
func moveMouse(_ p: CGPoint) {
    post(CGEvent(mouseEventSource: evSrc, mouseType: .mouseMoved, mouseCursorPosition: p, mouseButton: .left))
    usleep(70_000)
}
func clickAt(_ p: CGPoint, right: Bool, count: Int) {
    moveMouse(p)
    let down: CGEventType = right ? .rightMouseDown : .leftMouseDown
    let up: CGEventType = right ? .rightMouseUp : .leftMouseUp
    let btn: CGMouseButton = right ? .right : .left
    for i in 1...count {
        let d = CGEvent(mouseEventSource: evSrc, mouseType: down, mouseCursorPosition: p, mouseButton: btn)
        d?.setIntegerValueField(.mouseEventClickState, value: Int64(i)); post(d)
        usleep(45_000)
        let u = CGEvent(mouseEventSource: evSrc, mouseType: up, mouseCursorPosition: p, mouseButton: btn)
        u?.setIntegerValueField(.mouseEventClickState, value: Int64(i)); post(u)
        usleep(90_000)
    }
}
func dragFrom(_ a: CGPoint, _ b: CGPoint) {
    moveMouse(a)
    post(CGEvent(mouseEventSource: evSrc, mouseType: .leftMouseDown, mouseCursorPosition: a, mouseButton: .left))
    usleep(120_000)
    let steps = 14
    for s in 1...steps {
        let f = CGFloat(s) / CGFloat(steps)
        let p = CGPoint(x: a.x + (b.x - a.x) * f, y: a.y + (b.y - a.y) * f)
        post(CGEvent(mouseEventSource: evSrc, mouseType: .leftMouseDragged, mouseCursorPosition: p, mouseButton: .left))
        usleep(18_000)
    }
    usleep(120_000)
    post(CGEvent(mouseEventSource: evSrc, mouseType: .leftMouseUp, mouseCursorPosition: b, mouseButton: .left))
}
let keyCodes: [String: CGKeyCode] = [
    "a": 0, "s": 1, "d": 2, "f": 3, "h": 4, "g": 5, "z": 6, "x": 7, "c": 8, "v": 9, "b": 11, "q": 12, "w": 13, "e": 14,
    "r": 15, "y": 16, "t": 17, "1": 18, "2": 19, "3": 20, "4": 21, "6": 22, "5": 23, "=": 24, "9": 25, "7": 26, "-": 27,
    "8": 28, "0": 29, "]": 30, "o": 31, "u": 32, "[": 33, "i": 34, "p": 35, "l": 37, "j": 38, "'": 39, "k": 40, ";": 41,
    "\\": 42, ",": 43, "/": 44, "n": 45, "m": 46, ".": 47, "`": 50,
    "return": 36, "enter": 36, "tab": 48, "space": 49, "delete": 51, "backspace": 51, "escape": 53, "esc": 53,
    "forwarddelete": 117, "home": 115, "end": 119, "pageup": 116, "pagedown": 121,
    "left": 123, "right": 124, "down": 125, "up": 126,
    "f1": 122, "f2": 120, "f3": 99, "f4": 118, "f5": 96, "f6": 97, "f7": 98, "f8": 100, "f9": 101, "f10": 109, "f11": 103, "f12": 111,
]
func pressKey(_ code: CGKeyCode, flags: CGEventFlags = []) {
    let d = CGEvent(keyboardEventSource: evSrc, virtualKey: code, keyDown: true); d?.flags = flags; post(d)
    usleep(25_000)
    let u = CGEvent(keyboardEventSource: evSrc, virtualKey: code, keyDown: false); u?.flags = flags; post(u)
    usleep(35_000)
}
func typeText(_ text: String) {
    var buf: [UniChar] = []
    func flush() {
        if buf.isEmpty { return }
        let d = CGEvent(keyboardEventSource: evSrc, virtualKey: 0, keyDown: true)
        d?.flags = []; d?.keyboardSetUnicodeString(stringLength: buf.count, unicodeString: buf); post(d)
        let u = CGEvent(keyboardEventSource: evSrc, virtualKey: 0, keyDown: false)
        u?.flags = []; u?.keyboardSetUnicodeString(stringLength: buf.count, unicodeString: buf); post(u)
        buf.removeAll(); usleep(12_000)
    }
    for ch in text {
        if ch == "\n" { flush(); pressKey(36); continue }
        if ch == "\t" { flush(); pressKey(48); continue }
        let units = Array(String(ch).utf16)
        if buf.count + units.count > 16 { flush() }
        buf.append(contentsOf: units)
    }
    flush()
}
func parseCombo(_ s: String) -> (CGKeyCode, CGEventFlags, String) {
    var flags: CGEventFlags = []
    var names: [String] = []
    var key: String? = nil
    let raw = s.lowercased()
    let parts = raw == "+" ? ["+"] : raw.split(separator: "+", omittingEmptySubsequences: false).map(String.init)
    for p0 in parts {
        let p = p0.trimmingCharacters(in: .whitespaces)
        switch p {
        case "cmd", "command", "meta", "super": flags.insert(.maskCommand); names.append("cmd")
        case "shift": flags.insert(.maskShift); names.append("shift")
        case "opt", "option", "alt": flags.insert(.maskAlternate); names.append("opt")
        case "ctrl", "control": flags.insert(.maskControl); names.append("ctrl")
        case "fn": flags.insert(.maskSecondaryFn); names.append("fn")
        default: if key != nil { die("Key combo \"\(s)\" has more than one key. Use the form cmd+shift+s.") }; key = p
        }
    }
    guard let k = key, let code = keyCodes[k] else {
        die("Unknown key in \"\(s)\". Use letters, digits, return, tab, space, escape, delete, up, down, left, right, home, end, pageup, pagedown, f1-f12, with cmd/shift/opt/ctrl joined by +.")
    }
    names.sort()
    let canon = (names + [k == "esc" ? "escape" : k]).joined(separator: "+")
    return (code, flags, canon)
}
// Combos that end or lock the session are never sent.
let forbiddenCombos: Set<String> = ["cmd+shift+q", "cmd+opt+shift+q", "cmd+ctrl+q", "cmd+ctrl+opt+eject", "cmd+opt+escape", "cmd+ctrl+opt+shift+q"]

// MARK: - screenshots and OCR
func runProc(_ path: String, _ args: [String]) -> Int32 {
    let p = Process(); p.executableURL = URL(fileURLWithPath: path); p.arguments = args
    p.standardOutput = FileHandle.nullDevice; p.standardError = FileHandle.nullDevice
    do { try p.run() } catch { return -1 }
    p.waitUntilExit(); return p.terminationStatus
}
func runCapture(_ path: String, _ args: [String]) -> (Int32, String, String) {
    let p = Process(); p.executableURL = URL(fileURLWithPath: path); p.arguments = args
    let o = Pipe(), e = Pipe(); p.standardOutput = o; p.standardError = e
    do { try p.run() } catch { return (-1, "", "\(error.localizedDescription)") }
    let od = o.fileHandleForReading.readDataToEndOfFile(), ed = e.fileHandleForReading.readDataToEndOfFile()
    p.waitUntilExit()
    return (p.terminationStatus, String(data: od, encoding: .utf8) ?? "", String(data: ed, encoding: .utf8) ?? "")
}
/// The vision helper lives in the neighbouring `local-vision` skill folder.
func lookScript() -> String {
    let exe = URL(fileURLWithPath: CommandLine.arguments[0]).resolvingSymlinksInPath()
    let here = exe.deletingLastPathComponent()
    let candidates = [here.deletingLastPathComponent().appendingPathComponent("local-vision/look.py").path,
                      NSHomeDirectory() + "/.lmstudio/skills/local-vision/look.py"]
    for c in candidates where FileManager.default.fileExists(atPath: c) { return c }
    die("The `local-vision` skill is not installed, so pictures cannot be described. Use `ui see` or `ui read` instead.")
}

/// Captures the app's front window (or the main display) to a PNG. Returns the captured area in screen points.
func capture(app: NSRunningApplication?, wholeScreen: Bool, to path: String) -> CGRect {
    needScreen()
    if wholeScreen || app == nil {
        guard runProc("/usr/sbin/screencapture", ["-x", "-m", "-t", "png", path]) == 0 else { die("screencapture failed.") }
        return CGDisplayBounds(CGMainDisplayID())
    }
    guard let w = windowList().first(where: { $0.pid == app!.processIdentifier }) else {
        die("\(app!.localizedName ?? "The app") has no window on screen. Run `ui focus` on it first, or use --screen.")
    }
    guard runProc("/usr/sbin/screencapture", ["-x", "-o", "-l\(w.id)", "-t", "png", path]) == 0,
          FileManager.default.fileExists(atPath: path) else { die("screencapture failed for the window.") }
    return w.bounds
}
func ocr(_ path: String, area: CGRect) -> [Node] {
    let req = VNRecognizeTextRequest()
    req.recognitionLevel = .accurate
    req.usesLanguageCorrection = false
    let h = VNImageRequestHandler(url: URL(fileURLWithPath: path), options: [:])
    do { try h.perform([req]) } catch { die("Text recognition failed: \(error.localizedDescription)") }
    var nodes: [Node] = []
    for o in req.results ?? [] {
        guard let c = o.topCandidates(1).first, c.confidence > 0.3 else { continue }
        let b = o.boundingBox
        var n = Node()
        n.role = "text"; n.label = clean(c.string, 120)
        n.x = Int(area.minX + b.midX * area.width)
        n.y = Int(area.minY + (1 - b.midY) * area.height)
        n.w = Int(b.width * area.width); n.h = Int(b.height * area.height)
        nodes.append(n)
    }
    // reading order: top to bottom in rows of about one text height, then left to right
    nodes.sort { a, b in abs(a.y - b.y) > 8 ? a.y < b.y : a.x < b.x }
    return nodes
}

// MARK: - menus
func normMenu(_ s: String) -> String {
    s.replacingOccurrences(of: "…", with: "...").trimmingCharacters(in: .whitespaces).lowercased()
}
func menuItemsOf(_ el: AXUIElement) -> [AXUIElement] {
    // a menu bar item or a menu item with a submenu holds one AXMenu child
    let kids = axEls(el, kAXChildrenAttribute)
    if let m = kids.first(where: { axStr($0, kAXRoleAttribute) == "AXMenu" }) { return axEls(m, kAXChildrenAttribute) }
    return kids
}
func shortcutOf(_ el: AXUIElement) -> String {
    guard let ch = axStr(el, kAXMenuItemCmdCharAttribute), !ch.isEmpty else { return "" }
    let m = (axAttr(el, kAXMenuItemCmdModifiersAttribute) as? NSNumber)?.intValue ?? 0
    var s = ""
    if m & 4 != 0 { s += "ctrl+" }
    if m & 2 != 0 { s += "opt+" }
    if m & 1 != 0 { s += "shift+" }
    if m & 8 == 0 { s += "cmd+" }
    return "  [" + s + ch.lowercased() + "]"
}
func resolveMenu(_ appEl: AXUIElement, _ path: [String]) -> (AXUIElement?, [AXUIElement]) {
    guard let bar = axEl(appEl, kAXMenuBarAttribute) else { die("This app exposes no menu bar.") }
    var items = axEls(bar, kAXChildrenAttribute)
    var current: AXUIElement? = nil
    for part in path {
        let q = normMenu(part)
        let titled = items.map { ($0, normMenu(axStr($0, kAXTitleAttribute) ?? "")) }
        var match = titled.first(where: { $0.1 == q })?.0
        if match == nil {
            let pre = titled.filter { !$0.1.isEmpty && $0.1.hasPrefix(q) }
            if pre.count == 1 { match = pre[0].0 }
        }
        guard let m = match else {
            let names = titled.map { $0.1 }.filter { !$0.isEmpty }.joined(separator: ", ")
            die("No menu item \"\(part)\" here. Available: \(names)")
        }
        current = m
        items = menuItemsOf(m)
    }
    return (current, items)
}

// MARK: - argument parsing
var argv = Array(CommandLine.arguments.dropFirst())
guard let cmd = argv.first else {
    out("""
    ui - see and operate Mac apps (text-only computer use)
      ui check [--prompt]            permissions, screen size, frontmost app
      ui apps                        running apps
      ui focus APP                   open or bring an app to the front
      ui see [--app APP] [--find TEXT] [--max N] [--all]   list the window's elements with refs (e1, e2...)
      ui read [--app APP | --screen] [--find TEXT]         OCR the window, text with refs (t1, t2...)
      ui click TARGET [--right] [--double]                 TARGET is e12, t7 or X,Y
      ui set REF TEXT                put text straight into a text field
      ui type TEXT [--enter]         type into the focused field
      ui key COMBO                   cmd+s, return, escape, cmd+shift+z ...
      ui scroll up|down|left|right [N] [--at TARGET]
      ui drag FROM TO
      ui menus [PATH] [--app APP]    list the menu bar, or the items under "File" or "File > Export"
      ui menu PATH [--app APP]       choose a menu item, e.g. "File > Save As..."
      ui wait TEXT [--gone] [--timeout SEC] [--app APP]    wait until an element with that label appears
      ui look "QUESTION" [--app APP | --screen]            a local vision model describes the window
      ui locate "THING" [--app APP | --screen]             a local vision model points at an icon or picture
      ui shot FILE.png [--app APP | --screen] [--overwrite]
      ui at X,Y                      which element and app are at a point
      ui log [-n N]                  recent actions
    Add --app APP to click, set, type, key, scroll or drag to refuse unless the action lands in that app.
    """)
    exit(0)
}
argv.removeFirst()
let flagNames: Set<String> = ["--right", "--double", "--all", "--screen", "--enter", "--prompt", "--overwrite", "--gone"]
let valueNames: Set<String> = ["--app", "--find", "--max", "--at", "--timeout", "-n"]
var opts: [String: String] = [:]
var pos: [String] = []
var idx = 0
while idx < argv.count {
    let a = argv[idx]
    if flagNames.contains(a) { opts[String(a.drop(while: { $0 == "-" }))] = "1" }
    else if valueNames.contains(a) {
        guard idx + 1 < argv.count else { die("\(a) needs a value.") }
        opts[String(a.drop(while: { $0 == "-" }))] = argv[idx + 1]; idx += 1
    } else if a == "--" { pos.append(contentsOf: argv[(idx + 1)...]); break }
    else if a.hasPrefix("--"), let eq = a.firstIndex(of: "="), valueNames.contains(String(a[..<eq])) {
        opts[String(a[..<eq].drop(while: { $0 == "-" }))] = String(a[a.index(after: eq)...])
    } else if a.hasPrefix("--app ") {
        opts["app"] = String(a.dropFirst(6))
    } else if a.hasPrefix("--") && a.count > 2 && !a.contains(" ") {
        die("Unknown option \(a). Run `ui` with no arguments for the list. To type text that starts with --, put -- before it.")
    } else { pos.append(a) }
    idx += 1
}
func settleAndReport(_ what: String) {
    usleep(350_000)
    out("OK \(what)")
    out("Front now: \(frontWindowTitle())")
    out("Run `ui see` to check the result before the next step.")
}

func snapshot(app: NSRunningApplication, showAll: Bool) -> (String, CGRect, [Node], Bool) {
    let appEl = appElement(app)
    guard let win = mainWindow(appEl) else {
        die("\(app.localizedName ?? "The app") has no open window. Open one (for example `ui key cmd+n` after `ui focus`), or check `ui apps`.")
    }
    let title = axStr(win, kAXTitleAttribute) ?? ""
    let frame = axFrame(win) ?? CGRect(x: 0, y: 0, width: 100000, height: 100000)
    let w = Walker(showAll: showAll)
    w.walk(win, clip: frame, parentLabel: "", depth: 0)
    // an open menu (context menu, popup or menu bar menu) is not inside the window
    if !w.nodes.contains(where: { $0.role == "menuitem" }), let f = axEl(appEl, kAXFocusedUIElementAttribute) {
        var cur: AXUIElement? = f
        var topMenu: AXUIElement? = nil
        for _ in 0..<12 {
            guard let c = cur else { break }
            if axStr(c, kAXRoleAttribute) == "AXMenu" { topMenu = c }
            cur = axEl(c, kAXParentAttribute)
        }
        if let m = topMenu { w.walk(m, clip: CGRect(x: -100000, y: -100000, width: 200000, height: 200000), parentLabel: "", depth: 0) }
    }
    var nodes = w.nodes
    for k in nodes.indices { nodes[k].ref = "e\(k + 1)" }
    return (title, frame, nodes, w.truncated)
}

switch cmd {

case "check":
    if opts["prompt"] != nil {
        let o = ["AXTrustedCheckOptionPrompt": true] as CFDictionary
        _ = AXIsProcessTrustedWithOptions(o)
        _ = CGRequestScreenCaptureAccess()
    }
    let ax = AXIsProcessTrusted(), sc = CGPreflightScreenCaptureAccess()
    out("Accessibility (see, click, type, menu): \(ax ? "granted" : "NOT granted")")
    out("Screen Recording (read, shot):           \(sc ? "granted" : "NOT granted")")
    if !ax || !sc {
        out("Only the user can grant these: System Settings > Privacy & Security > Accessibility, and")
        out("Screen & System Audio Recording. Switch on Bionic in each, then restart Bionic.")
        if opts["prompt"] == nil { out("Run `ui check --prompt` once to make macOS add Bionic to those lists.") }
    }
    let b = CGDisplayBounds(CGMainDisplayID())
    out("Main display: \(Int(b.width))x\(Int(b.height)) points. Coordinates are points from the top-left corner.")
    out("Frontmost app: \(appDesc(frontApp()))")
    out("Paused by user (STOP file): \(FileManager.default.fileExists(atPath: stopPath) ? "YES" : "no")")
    out("State folder: \(stateDir)")
    exit(ax ? 0 : EX_PERM)

case "apps":
    let f = frontApp()?.processIdentifier
    for a in guiApps().sorted(by: { ($0.localizedName ?? "") < ($1.localizedName ?? "") }) {
        let mark = a.processIdentifier == f ? "*" : " "
        let prot = blockReason(a.bundleIdentifier) != nil ? "  [protected: never operated]" : ""
        out("\(mark) \(a.localizedName ?? "?")  (\(a.bundleIdentifier ?? "-"))\(a.isHidden ? "  hidden" : "")\(prot)")
    }
    out("* = frontmost")

case "focus":
    guard let name = pos.first else { die("Usage: ui focus APP") }
    needNotStopped()
    var rc: Int32
    if let a = findApp(name), let b = a.bundleIdentifier { rc = runProc("/usr/bin/open", ["-b", b]) }
    else { rc = runProc("/usr/bin/open", ["-a", name]) }
    if rc != 0 { die("Could not open \"\(name)\". Check the name with `ui apps` or look in /Applications.") }
    var ok = false
    for _ in 0..<30 {
        usleep(150_000)
        if let f = frontApp(), let t = findApp(name), f.processIdentifier == t.processIdentifier { ok = true; break }
    }
    logAction("focus \(name)")
    out(ok ? "OK \(appDesc(frontApp())) is frontmost." : "Opened \"\(name)\", but the frontmost app is \(appDesc(frontApp())). Wait a moment and run `ui apps`.")

case "see":
    needAX()
    let app = targetApp(opts)
    if isSecretApp(app.bundleIdentifier) { die("BLOCKED: \(app.localizedName ?? "that app") shows secrets. Computer use does not read it.", EX_BLOCKED) }
    let (title, frame, nodes, truncated) = snapshot(app: app, showAll: opts["all"] != nil)
    saveRefs(kind: "ax", app: app, window: title, nodes: nodes)
    out("APP: \(appDesc(app))\(app.processIdentifier == frontApp()?.processIdentifier ? "" : "  (NOT frontmost: run `ui focus` before clicking)")")
    out("WINDOW: \"\(clean(title, 90))\"  \(Int(frame.width))x\(Int(frame.height)) at (\(Int(frame.minX)),\(Int(frame.minY)))")
    if let r = blockReason(app.bundleIdentifier) { out("NOTE: this is \(r). You may read it, but every action on it is refused.") }
    var shown = nodes
    if let q = opts["find"]?.lowercased() { shown = nodes.filter { $0.label.lowercased().contains(q) || $0.role.contains(q) } }
    let maxN = Int(opts["max"] ?? "") ?? 150
    for n in shown.prefix(maxN) {
        out("[\(n.ref)] \(n.role)\(n.label.isEmpty ? "" : " \"\(n.label)\"")\(n.extra)  @(\(n.x),\(n.y))")
    }
    if shown.count > maxN { out("… \(shown.count - maxN) more not shown. Narrow with --find TEXT, or raise --max.") }
    if nodes.isEmpty {
        out("No elements found. This app may not expose its interface. Try `ui read` (OCR) instead.")
    } else if shown.isEmpty {
        out("Nothing matches --find. Run `ui see` without it.")
    }
    if truncated { out("NOTE: the window is very large; the list was cut short. Use --find TEXT.") }
    out("\(nodes.count) elements. Act with: ui click e7 | ui set e7 \"text\"")

case "read":
    let whole = opts["screen"] != nil
    let app = targetApp(opts)
    if isSecretApp(app.bundleIdentifier) || (whole && isSecretApp(frontApp()?.bundleIdentifier)) {
        die("BLOCKED: a password manager is in view. Computer use does not read it.", EX_BLOCKED)
    }
    let tmp = NSTemporaryDirectory() + "ui-read-\(getpid()).png"
    defer { try? FileManager.default.removeItem(atPath: tmp) }
    let area = capture(app: app, wholeScreen: whole, to: tmp)
    var nodes = ocr(tmp, area: area)
    for k in nodes.indices { nodes[k].ref = "t\(k + 1)" }
    saveRefs(kind: "ocr", app: app, window: whole ? "screen" : "window", nodes: nodes)
    out(whole ? "SCREEN (main display), text found by OCR:" : "APP: \(appDesc(app)), front window, text found by OCR:")
    var shown = nodes
    if let q = opts["find"]?.lowercased() { shown = nodes.filter { $0.label.lowercased().contains(q) } }
    for n in shown.prefix(Int(opts["max"] ?? "") ?? 200) { out("[\(n.ref)] \"\(n.label)\"  @(\(n.x),\(n.y))") }
    if shown.isEmpty { out(nodes.isEmpty ? "No text recognised." : "Nothing matches --find.") }
    out("\(nodes.count) text lines. OCR sees text only, not buttons or icons. Click with: ui click t4")

case "click":
    guard let ts = pos.first else { die("Usage: ui click TARGET [--right] [--double]   (TARGET: e12, t7 or X,Y)") }
    needAX(); needNotStopped()
    let t = resolveTarget(ts)
    let owner = checkPointTarget(t, verb: "click")
    let right = opts["right"] != nil, dbl = opts["double"] != nil
    clickAt(t.point, right: right, count: dbl ? 2 : 1)
    let what = "\(right ? "right-" : dbl ? "double-" : "")clicked \(t.desc) in \(owner?.localizedName ?? "?") @(\(Int(t.point.x)),\(Int(t.point.y)))"
    logAction(what)
    settleAndReport(what)

case "set":
    guard pos.count >= 2 else { die("Usage: ui set REF TEXT   (REF from `ui see`, a text field)") }
    needAX(); needNotStopped()
    let t = resolveTarget(pos[0])
    guard t.kind == "ax" else { die("`ui set` needs an element ref from `ui see` (e12). For other places, click then `ui type`.") }
    _ = checkPointTarget(t, verb: "set")
    let sys = AXUIElementCreateSystemWide()
    var hit: AXUIElement?
    AXUIElementCopyElementAtPosition(sys, Float(t.point.x), Float(t.point.y), &hit)
    var field: AXUIElement? = nil
    var cur = hit
    for _ in 0..<5 {
        guard let c = cur else { break }
        let i = info(c)
        if isSecure(i) {
            logAction("REFUSED set \(t.desc) reason=password-field")
            die("BLOCKED: that is a password field. Never type passwords. Ask the user to type it themselves.", EX_BLOCKED)
        }
        if ["AXTextField", "AXTextArea", "AXComboBox"].contains(i.role) { field = c; break }
        cur = axEl(c, kAXParentAttribute)
    }
    guard let f = field else { die("\(t.desc) is not a text field. Click it and use `ui type` instead.") }
    var settable: DarwinBoolean = false
    AXUIElementIsAttributeSettable(f, kAXValueAttribute as CFString, &settable)
    guard settable.boolValue, AXUIElementSetAttributeValue(f, kAXValueAttribute as CFString, pos[1] as CFString) == .success else {
        die("This field does not accept a direct value. Use: ui click \(pos[0])  then  ui key cmd+a  then  ui type \"...\"")
    }
    AXUIElementSetAttributeValue(f, kAXFocusedAttribute as CFString, kCFBooleanTrue)
    let what = "set \(t.desc) to \(pos[1].count) characters"
    logAction(what)
    settleAndReport(what)

case "type":
    guard let text = pos.first else { die("Usage: ui type TEXT [--enter]") }
    needAX(); needNotStopped()
    let a = checkKeyboardTarget(verb: "type")
    if focusedIsSecure() {
        logAction("REFUSED type app=\(a?.localizedName ?? "?") reason=password-field")
        die("BLOCKED: the focused field is a password field. Never type passwords. Ask the user to type it themselves.", EX_BLOCKED)
    }
    typeText(text)
    if opts["enter"] != nil { pressKey(36) }
    let what = "typed \(text.count) characters\(opts["enter"] != nil ? " + return" : "") into \(a?.localizedName ?? "?")"
    logAction(what)
    settleAndReport(what)

case "key":
    guard let combo = pos.first else { die("Usage: ui key COMBO   (cmd+s, return, escape, cmd+shift+z)") }
    needAX(); needNotStopped()
    let (code, flags, canon) = parseCombo(combo)
    if forbiddenCombos.contains(canon) {
        logAction("REFUSED key \(canon) reason=session-combo")
        die("BLOCKED: \(canon) logs out, locks or force-quits. Computer use never sends it.", EX_BLOCKED)
    }
    let a = checkKeyboardTarget(verb: "key")
    if canon == "cmd+v" && focusedIsSecure() { die("BLOCKED: the focused field is a password field.", EX_BLOCKED) }
    pressKey(code, flags: flags)
    let what = "pressed \(canon) in \(a?.localizedName ?? "?")"
    logAction(what)
    settleAndReport(what)

case "scroll":
    guard let dir = pos.first, ["up", "down", "left", "right"].contains(dir) else { die("Usage: ui scroll up|down|left|right [N] [--at TARGET]") }
    needAX(); needNotStopped()
    let n = Int32(pos.count > 1 ? (Int(pos[1]) ?? 5) : 5)
    var t: Target
    if let at = opts["at"] { t = resolveTarget(at) }
    else {
        guard let a = frontApp(), let w = windowList().first(where: { $0.pid == a.processIdentifier }) else { die("No front window to scroll. Use --at TARGET.") }
        t = Target(point: CGPoint(x: w.bounds.midX, y: w.bounds.midY), desc: "window centre", pid: nil, role: nil, label: nil, age: nil, kind: "point")
    }
    let owner = checkPointTarget(t, verb: "scroll")
    moveMouse(t.point)
    let dy: Int32 = dir == "up" ? n : dir == "down" ? -n : 0
    let dx: Int32 = dir == "left" ? n : dir == "right" ? -n : 0
    post(CGEvent(scrollWheelEvent2Source: evSrc, units: .line, wheelCount: 2, wheel1: dy, wheel2: dx, wheel3: 0))
    let what = "scrolled \(dir) \(n) in \(owner?.localizedName ?? "?")"
    logAction(what)
    settleAndReport(what)

case "drag":
    guard pos.count >= 2 else { die("Usage: ui drag FROM TO   (each: e12, t7 or X,Y)") }
    needAX(); needNotStopped()
    let a = resolveTarget(pos[0]), b = resolveTarget(pos[1])
    let o1 = checkPointTarget(a, verb: "drag")
    _ = checkPointTarget(b, verb: "drag")
    dragFrom(a.point, b.point)
    let what = "dragged \(a.desc) to \(b.desc) in \(o1?.localizedName ?? "?")"
    logAction(what)
    settleAndReport(what)

case "menus", "menu":
    needAX()
    let app = targetApp(opts)
    let appEl = appElement(app)
    let path = (pos.first ?? "").split(separator: ">").map { $0.trimmingCharacters(in: .whitespaces) }.filter { !$0.isEmpty }
    if cmd == "menus" {
        let (_, items) = resolveMenu(appEl, path)
        out("MENU of \(app.localizedName ?? "?")\(path.isEmpty ? "" : ": " + path.joined(separator: " > "))")
        for it in items {
            let t = axStr(it, kAXTitleAttribute) ?? ""
            if t.isEmpty { continue }
            let en = (axAttr(it, kAXEnabledAttribute) as? NSNumber)?.boolValue ?? true
            let sub = !path.isEmpty && axEls(it, kAXChildrenAttribute).contains(where: { axStr($0, kAXRoleAttribute) == "AXMenu" })
            out("  \(t)\(sub ? " >" : "")\(shortcutOf(it))\(en ? "" : "  (disabled)")")
        }
        out("Choose with: ui menu \"\((path + ["Item"]).joined(separator: " > "))\"")
        break
    }
    guard !path.isEmpty else { die("Usage: ui menu \"File > Save As...\"   (list first with `ui menus` or `ui menus \"File\"`)") }
    needNotStopped()
    if let r = blockReason(app.bundleIdentifier) {
        logAction("REFUSED menu \(path.joined(separator: " > ")) app=\(app.localizedName ?? "?") reason=protected")
        die("BLOCKED: \(app.localizedName ?? "that app") is \(r). Computer use never operates it.", EX_BLOCKED)
    }
    if normMenu(path[0]) == "apple" {
        die("BLOCKED: the Apple menu (log out, restart, shut down, System Settings) is never operated. Ask the user.", EX_BLOCKED)
    }
    if app.processIdentifier != frontApp()?.processIdentifier {
        die("\(app.localizedName ?? "That app") is not frontmost. Run `ui focus \"\(app.localizedName ?? "")\"` first.")
    }
    let (item, sub) = resolveMenu(appEl, path)
    guard let it = item else { die("Menu item not found.") }
    if !((axAttr(it, kAXEnabledAttribute) as? NSNumber)?.boolValue ?? true) {
        die("\"\(path.joined(separator: " > "))\" is disabled right now (greyed out). Check what it needs with `ui see`.")
    }
    if path.count == 1 || axEls(it, kAXChildrenAttribute).contains(where: { axStr($0, kAXRoleAttribute) == "AXMenu" }) {
        let names = sub.compactMap { axStr($0, kAXTitleAttribute) }.filter { !$0.isEmpty }.joined(separator: ", ")
        die("\"\(path.joined(separator: " > "))\" is a menu, not an action. Its items: \(names)")
    }
    let e = AXUIElementPerformAction(it, kAXPressAction as CFString)
    // a menu item that opens a dialog can answer late: that is still a success
    guard e == .success || e == .cannotComplete else { die("The menu item could not be chosen (error \(e.rawValue)).") }
    let what = "chose menu \(path.joined(separator: " > ")) in \(app.localizedName ?? "?")"
    logAction(what)
    settleAndReport(what)

case "wait":
    guard let text = pos.first?.lowercased() else { die("Usage: ui wait TEXT [--gone] [--timeout SEC] [--app APP]") }
    needAX()
    let app = targetApp(opts)
    if isSecretApp(app.bundleIdentifier) { die("BLOCKED: that app shows secrets.", EX_BLOCKED) }
    let timeout = min(Double(opts["timeout"] ?? "") ?? 10, 60)
    let gone = opts["gone"] != nil
    let end = Date().addingTimeInterval(timeout)
    while true {
        let appEl = appElement(app)
        var found: Node? = nil
        if let win = mainWindow(appEl) {
            let w = Walker(showAll: false)
            w.walk(win, clip: axFrame(win) ?? .infinite, parentLabel: "", depth: 0)
            found = w.nodes.first(where: { $0.label.lowercased().contains(text) })
        }
        if gone && found == nil { out("OK \"\(text)\" is gone."); exit(0) }
        if !gone, let f = found { out("OK found \(f.role) \"\(f.label)\". Run `ui see` to get its ref."); exit(0) }
        if Date() > end { die("TIMEOUT after \(Int(timeout))s: \"\(text)\" \(gone ? "is still there" : "did not appear"). Run `ui see` to look at the window.", EX_STALE) }
        usleep(400_000)
    }

case "shot":
    guard let file = pos.first else { die("Usage: ui shot FILE.png [--app APP | --screen] [--overwrite]") }
    let path = (file as NSString).expandingTildeInPath
    if FileManager.default.fileExists(atPath: path) && opts["overwrite"] == nil { die("\(path) exists. Choose another name or add --overwrite.") }
    let whole = opts["screen"] != nil
    let app = targetApp(opts)
    if isSecretApp(app.bundleIdentifier) || (whole && isSecretApp(frontApp()?.bundleIdentifier)) {
        die("BLOCKED: a password manager is in view. Computer use does not capture it.", EX_BLOCKED)
    }
    let area = capture(app: app, wholeScreen: whole, to: path)
    logAction("shot \(whole ? "screen" : app.localizedName ?? "?") -> \(path)")
    out("OK saved \(path)  (\(Int(area.width))x\(Int(area.height)) points\(whole ? ", main display" : ", front window of " + (app.localizedName ?? "?")))")
    out("You cannot see images yourself. Use `ui look \"question\"` to have the local vision model describe the window.")

case "at":
    guard let ts = pos.first else { die("Usage: ui at X,Y   (what is at this point)") }
    needAX()
    let t = resolveTarget(ts)
    let sys = AXUIElementCreateSystemWide()
    AXUIElementSetMessagingTimeout(sys, 1.5)
    var hit: AXUIElement?
    let e = AXUIElementCopyElementAtPosition(sys, Float(t.point.x), Float(t.point.y), &hit)
    if let h = hit {
        let i = info(h)
        let a = NSRunningApplication(processIdentifier: axPid(h))
        if isSecretApp(a?.bundleIdentifier) {
            out("At (\(Int(t.point.x)),\(Int(t.point.y))): an element in \(appDesc(a)) (not read: this app shows secrets)")
        } else {
            out("At (\(Int(t.point.x)),\(Int(t.point.y))): \(roleName(i)) \"\(labelOf(i))\"\(extraOf(i)) in \(appDesc(a))")
        }
        if let r = blockReason(a?.bundleIdentifier) { out("This is \(r): actions here are refused.") }
    } else {
        let w = windowList().first(where: { $0.bounds.contains(t.point) })
        let a = w.flatMap { NSRunningApplication(processIdentifier: $0.pid) }
        out("At (\(Int(t.point.x)),\(Int(t.point.y))): no element (code \(e.rawValue)). Topmost window there: \(appDesc(a))")
    }

case "look", "locate":
    guard let q = pos.first else {
        die(cmd == "look" ? "Usage: ui look \"question about the window\" [--app APP | --screen]"
                          : "Usage: ui locate \"the thing to find\" [--app APP | --screen]")
    }
    let whole = opts["screen"] != nil
    let app = targetApp(opts)
    if isSecretApp(app.bundleIdentifier) || (whole && isSecretApp(frontApp()?.bundleIdentifier)) {
        die("BLOCKED: a password manager is in view. Computer use does not capture it.", EX_BLOCKED)
    }
    let script = lookScript()
    let tmp = NSTemporaryDirectory() + "ui-look-\(getpid()).png"
    defer { try? FileManager.default.removeItem(atPath: tmp) }
    let area = capture(app: app, wholeScreen: whole, to: tmp)
    var args = [script, tmp]
    if cmd == "look" { args.append(q) }
    else { args += ["--find", q, "--area", "\(Int(area.minX)),\(Int(area.minY)),\(Int(area.width)),\(Int(area.height))"] }
    let (rc, so, se) = runCapture("/usr/bin/python3", args)
    if rc != 0 { die(se.isEmpty ? "The vision helper failed." : se.trimmingCharacters(in: .whitespacesAndNewlines), rc == 3 ? EX_PERM : EX_USAGE) }
    logAction("\(cmd) \(whole ? "screen" : app.localizedName ?? "?"): \(clean(q, 60))")
    out(whole ? "SCREEN (main display), seen by the local vision model:" : "APP: \(appDesc(app)), front window, seen by the local vision model:")
    out(so.trimmingCharacters(in: .whitespacesAndNewlines))
    if cmd == "locate", let r = so.range(of: #"FOUND near screen point (\d+),(\d+)"#, options: .regularExpression) {
        let nums = so[r].split(whereSeparator: { !$0.isNumber }).compactMap { Double($0) }
        if nums.count == 2, AXIsProcessTrusted() {
            let sys = AXUIElementCreateSystemWide()
            AXUIElementSetMessagingTimeout(sys, 1.5)
            var hit: AXUIElement?
            AXUIElementCopyElementAtPosition(sys, Float(nums[0]), Float(nums[1]), &hit)
            if let h = hit, axPid(h) != app.processIdentifier {
                // another app is on top there: say so, but do not print what that app shows
                let other = NSRunningApplication(processIdentifier: axPid(h))?.localizedName ?? "another app"
                out("That point is covered by \(other) right now. Run `ui focus \"\(app.localizedName ?? "")\"` first, then `ui locate` again.")
            } else {
                if let h = hit {
                    let i = info(h)
                    out("The element at that point is: \(roleName(i)) \"\(labelOf(i))\"\(extraOf(i))")
                }
                out("If that is the right thing, click it with: ui click \(Int(nums[0])),\(Int(nums[1])) --app \"\(app.localizedName ?? "")\"")
            }
        }
    }

case "log":
    let n = Int(opts["n"] ?? "") ?? 20
    guard let s = try? String(contentsOfFile: logPath, encoding: .utf8) else { out("No actions logged yet."); break }
    for l in s.split(separator: "\n").suffix(n) { out(String(l)) }

default:
    die("Unknown command \"\(cmd)\". Run `ui` with no arguments for the list.")
}
