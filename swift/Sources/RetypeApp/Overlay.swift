import AppKit

/// overlay.py: the suggestion popup — never takes focus, ignores the mouse,
/// on every Space, below the caret when the app reports it.
final class Overlay {
    static let width: CGFloat = 440, height: CGFloat = 44
    private let window: NSPanel
    private let label: NSTextField

    init() {
        window = NSPanel(contentRect: NSRect(x: 0, y: 0, width: Self.width, height: Self.height),
                         styleMask: [.borderless, .nonactivatingPanel],
                         backing: .buffered, defer: false)
        window.isFloatingPanel = true
        window.level = .floating
        window.collectionBehavior = [.canJoinAllSpaces]
        window.ignoresMouseEvents = true
        let content = NSView(frame: NSRect(x: 0, y: 0, width: Self.width, height: Self.height))
        let glass = Glass.install(content, in: window)
        label = NSTextField(frame: NSRect(x: 14, y: 11, width: Self.width - 28, height: 22))
        label.isBezeled = false
        label.drawsBackground = false
        label.isEditable = false
        label.isSelectable = false
        label.textColor = Glass.text(glass)
        label.font = .systemFont(ofSize: 13)
        content.addSubview(label)
    }

    var visible: Bool { window.isVisible }

    func show(_ suggestion: String, hint: String, caret: CGRect?) {
        label.stringValue = "⌨  \(suggestion)    \(hint)"
        let origin = caret.flatMap(originAtCaret) ?? fallbackOrigin()
        window.setFrameOrigin(origin)
        window.orderFront(nil)
    }

    func hide() { window.orderOut(nil) }

    /// caret.popup_origin: below the caret, above it when there is no room,
    /// clamped to the caret's screen.
    private func originAtCaret(_ caret: CGRect) -> NSPoint? {
        let screens = NSScreen.screens
        guard let primary = screens.first else { return nil }
        let primaryHeight = primary.frame.height
        let point = NSPoint(x: caret.minX, y: primaryHeight - caret.minY - caret.height / 2)
        guard let screen = screens.first(where: { $0.frame.contains(point) }) else { return nil }
        let f = screen.visibleFrame
        let gap: CGFloat = 6
        let caretBottom = primaryHeight - (caret.minY + caret.height)
        let caretTop = primaryHeight - caret.minY
        var y = caretBottom - gap - Self.height
        if y < f.minY { y = caretTop + gap }
        y = min(max(y, f.minY), f.maxY - Self.height)
        let x = min(max(caret.minX, f.minX), f.maxX - Self.width)
        return NSPoint(x: x, y: y)
    }

    private func fallbackOrigin() -> NSPoint {
        let mouse = NSEvent.mouseLocation
        let screen = NSScreen.screens.first { $0.frame.contains(mouse) } ?? NSScreen.main
        let f = screen?.frame ?? NSRect(x: 0, y: 0, width: 1440, height: 900)
        return NSPoint(x: f.minX + (f.width - Self.width) / 2, y: f.minY + 60)
    }
}
