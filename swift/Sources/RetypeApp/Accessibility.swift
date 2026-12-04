import AppKit
import ApplicationServices
import RetypeCore

/// The Accessibility reads: is the focus a password field (main._in_password_field),
/// is the frontmost app a terminal (main._in_terminal_app), and where the caret
/// is (caret.py). Positions and roles — and, only when Ctrl+Opt+N is pressed, the
/// selected text (`selectedText`), never in a secure context, never logged or kept.
enum Accessibility {
    static let timeout: Float = 0.25
    static let systemWide: AXUIElement = {
        let el = AXUIElementCreateSystemWide()
        AXUIElementSetMessagingTimeout(el, timeout)
        return el
    }()

    static let terminals: Set<String> = [
        "com.apple.Terminal", "com.googlecode.iterm2", "co.zeit.hyper",
        "net.kovidgoyal.kitty", "io.alacritty", "com.github.wez.wezterm",
        "dev.warp.Warp-Stable", "org.tabby",
    ]

    static var trusted: Bool { AXIsProcessTrusted() }

    /// The three access checks (only Accessibility and post gate the taps; listen is
    /// reported but not required). Never prompts.
    static func probe() -> TapAccess {
        TapAccess(listen: CGPreflightListenEventAccess(), post: CGPreflightPostEventAccess(),
                  trusted: AXIsProcessTrusted())
    }

    /// Argument that makes the binary answer `freshProbe` and exit (see main.swift).
    static let probeArgument = "--probe-access"

    /// Ask a new copy of this binary whether access is granted. In-process
    /// `AXIsProcessTrusted` is cached and stays true after the app is removed (−)
    /// from the Accessibility list; a new process asks TCC again, and as our child it
    /// is checked under our identity. nil = no answer: the child could not start, timed
    /// out, crashed, or exited with anything but 0 (granted) / 1 (not granted).
    /// Blocks the caller until the child exits: never call it from a tap callback.
    static func freshProbe(timeout: TimeInterval = 2) -> Bool? {
        guard let path = Bundle.main.executablePath else { return nil }
        let child = Process()
        child.executableURL = URL(fileURLWithPath: path)
        child.arguments = [probeArgument]
        child.standardInput = FileHandle.nullDevice
        child.standardOutput = FileHandle.nullDevice
        child.standardError = FileHandle.nullDevice
        let done = DispatchSemaphore(value: 0)
        child.terminationHandler = { _ in done.signal() }
        do { try child.run() } catch { return nil }
        // A semaphore, not waitUntilExit: that spins the run loop, which would let the
        // tap callbacks run re-entrantly.
        guard done.wait(timeout: .now() + timeout) == .success else {
            child.terminate()
            return nil
        }
        guard child.terminationReason == .exit else { return nil }
        switch child.terminationStatus {
        case 0: return true
        case 1: return false
        default: return nil
        }
    }

    static func requestTrust() {
        let key = kAXTrustedCheckOptionPrompt.takeUnretainedValue() as String
        AXIsProcessTrustedWithOptions([key: true] as CFDictionary)
    }

    /// A CF value as an AXUIElement / AXValue — checked by type id, never
    /// force-cast: a third-party accessibility bridge may answer `.success`
    /// with something else, and a crash here would take the tap down on an
    /// ordinary keystroke (macOS API review).
    static func element(_ value: CFTypeRef?) -> AXUIElement? {
        guard let value, CFGetTypeID(value) == AXUIElementGetTypeID() else { return nil }
        return (value as! AXUIElement)
    }

    static func axValue(_ value: CFTypeRef?) -> AXValue? {
        guard let value, CFGetTypeID(value) == AXValueGetTypeID() else { return nil }
        return (value as! AXValue)
    }

    private static func attribute(_ el: AXUIElement, _ name: String) -> (AXError, CFTypeRef?) {
        var value: CFTypeRef?
        let err = AXUIElementCopyAttributeValue(el, name as CFString, &value)
        return (err, value)
    }

    /// An app too slow to answer counts as secure: silence for one keystroke
    /// is harmless, guessing "not a password field" is not.
    static func inPasswordField() -> Bool {
        let (err, focused) = attribute(systemWide, kAXFocusedUIElementAttribute)
        if err == .cannotComplete { return true }
        guard err == .success, focused != nil else { return false }
        // Something that is not an element, on success: unknown, so secure.
        guard let el = element(focused) else { return true }
        let (err2, role) = attribute(el, kAXRoleAttribute)
        if err2 == .cannotComplete { return true }
        return err2 == .success && (role as? String) == "AXSecureTextField"
    }

    static func inTerminal() -> Bool {
        guard let id = NSWorkspace.shared.frontmostApplication?.bundleIdentifier else {
            return false
        }
        return terminals.contains(id)
    }

    static func inSecureContext() -> Bool { inPasswordField() || inTerminal() }

    private static func bounds(_ el: AXUIElement, _ location: Int, _ length: Int) -> CGRect? {
        var range = CFRange(location: location, length: length)
        guard let axRange = AXValueCreate(.cfRange, &range) else { return nil }
        var value: CFTypeRef?
        let err = AXUIElementCopyParameterizedAttributeValue(
            el, kAXBoundsForRangeParameterizedAttribute as CFString, axRange, &value)
        guard err == .success, let ax = axValue(value) else { return nil }
        var rect = CGRect.zero
        guard AXValueGetValue(ax, .cgRect, &rect) else { return nil }
        return rect.width == 0 && rect.height == 0 ? nil : rect
    }

    /// The focused element's selection, for Ctrl+Opt+N only. nil in a password
    /// field or terminal, or when nothing is selected. The caller keeps it in
    /// memory for the popup and never logs it.
    /// `secureChecked`: the caller has just checked `inSecureContext` (saves a
    /// second Accessibility round trip).
    static func selectedText(secureChecked: Bool = false) -> String? {
        guard secureChecked || !inSecureContext() else { return nil }
        let (err, focused) = attribute(systemWide, kAXFocusedUIElementAttribute)
        guard err == .success, let el = element(focused) else { return nil }
        let (err2, value) = attribute(el, kAXSelectedTextAttribute)
        guard err2 == .success, let text = value as? String, !text.isEmpty else { return nil }
        return text
    }

    /// Caret rect in Accessibility coordinates (top-left origin), or nil.
    static func caretRect() -> CGRect? {
        let (err, focused) = attribute(systemWide, kAXFocusedUIElementAttribute)
        guard err == .success, let el = element(focused) else { return nil }
        let (err2, rangeValue) = attribute(el, kAXSelectedTextRangeAttribute)
        guard err2 == .success, let ax = axValue(rangeValue) else { return nil }
        var range = CFRange()
        guard AXValueGetValue(ax, .cfRange, &range) else { return nil }
        if let rect = bounds(el, range.location, range.length) { return rect }
        return range.location > 0 ? bounds(el, range.location - 1, 1) : nil
    }
}
