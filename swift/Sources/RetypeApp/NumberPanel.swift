import AppKit
import RetypeCore

/// The Ctrl+Opt+N popup: one line per language ("th: เก้าร้อยยี่สิบ"), below the
/// caret. Never takes focus — the keys reach it through the event tap (Daemon);
/// a click on a line picks it.
final class NumberPanel {
    static let rowHeight: CGFloat = 28, headerHeight: CGFloat = 24, pad: CGFloat = 10
    static let minWidth: CGFloat = 280, maxWidth: CGFloat = 640
    private static let font = NSFont.systemFont(ofSize: 14)
    private static let tagFont = NSFont.monospacedSystemFont(ofSize: 12, weight: .medium)

    /// (tag, reading); empty with a `note` when there is nothing to read.
    private(set) var rows: [(code: String, text: String)] = []
    private(set) var selected = 0
    var onPick: (Int) -> Void = { _ in }
    private let window: NSPanel
    private let content = PanelView()
    /// Liquid Glass (macOS 26+) or the dark panel.
    private var glass = false

    init() {
        window = NSPanel(contentRect: NSRect(x: 0, y: 0, width: Self.minWidth, height: 80),
                         styleMask: [.borderless, .nonactivatingPanel],
                         backing: .buffered, defer: false)
        window.isFloatingPanel = true
        window.level = .floating
        window.collectionBehavior = [.canJoinAllSpaces]
        window.becomesKeyOnlyIfNeeded = true
        glass = Glass.install(content, in: window)
        content.fillsDark = !glass
        content.onClick = { [weak self] y in self?.click(atY: y) }
    }

    var visible: Bool { window.isVisible }
    var frame: NSRect { window.frame }

    /// `header` names the value and the mode; `note` replaces the rows when empty.
    func show(header: String, rows: [(code: String, text: String)], note: String,
              caret: CGRect?, keepPlace: Bool = false) {
        self.rows = rows
        selected = min(selected, max(rows.count - 1, 0))
        if !keepPlace { selected = 0 }
        let lines = rows.isEmpty ? [note] : rows.map { "\($0.code): \($0.text)" }
        let widest = ([header] + lines).map { measure($0) }.max() ?? 0
        let w = min(max(widest + 2 * Self.pad + 8, Self.minWidth), Self.maxWidth)
        let h = Self.headerHeight + CGFloat(max(lines.count, 1)) * Self.rowHeight + Self.pad
        let origin = keepPlace && visible
            ? NSPoint(x: window.frame.minX, y: window.frame.maxY - h)
            : (caret.flatMap { originAtCaret($0, w, h) } ?? fallbackOrigin(w, h))
        window.setFrame(NSRect(x: origin.x, y: origin.y, width: w, height: h), display: false)
        draw(header: header, note: note, width: w, height: h)
        window.orderFront(nil)
    }

    func hide() { window.orderOut(nil) }

    func move(_ delta: Int) {
        guard !rows.isEmpty else { return }
        selected = (selected + delta + rows.count) % rows.count
        highlight()
    }

    var selectedText: String? { rows.indices.contains(selected) ? rows[selected].text : nil }

    // ── drawing ─────────────────────────────────────────────────────────────

    private var lineViews: [NSView] = []

    private func draw(header: String, note: String, width: CGFloat, height: CGFloat) {
        content.subviews.forEach { $0.removeFromSuperview() }
        lineViews = []
        let head = label(header, .systemFont(ofSize: 11), Glass.secondary(glass))
        head.frame = NSRect(x: Self.pad, y: 5, width: width - 2 * Self.pad, height: 16)
        content.addSubview(head)
        if rows.isEmpty {
            let l = label(note, Self.font, Glass.text(glass))
            l.frame = rowFrame(0, width)
            content.addSubview(l)
            return
        }
        for (i, row) in rows.enumerated() {
            let back = NSView(frame: NSRect(x: 4, y: Self.headerHeight + CGFloat(i) * Self.rowHeight,
                                            width: width - 8, height: Self.rowHeight))
            back.wantsLayer = true
            back.layer?.cornerRadius = 5
            let tag = label("\(row.code):", Self.tagFont, Glass.secondary(glass))
            tag.frame = NSRect(x: Self.pad - 4, y: 5, width: 30, height: 18)
            let text = label(row.text, Self.font, Glass.text(glass))
            text.frame = NSRect(x: Self.pad + 28, y: 3, width: width - 2 * Self.pad - 36, height: 22)
            if measure(row.text) > text.frame.width { text.toolTip = row.text }
            back.addSubview(tag)
            back.addSubview(text)
            content.addSubview(back)
            lineViews.append(back)
        }
        highlight()
    }

    private func highlight() {
        for (i, v) in lineViews.enumerated() {
            v.layer?.backgroundColor = i == selected
                ? NSColor.controlAccentColor.withAlphaComponent(glass ? 0.35 : 0.55).cgColor : nil
        }
    }

    private func rowFrame(_ i: Int, _ width: CGFloat) -> NSRect {
        NSRect(x: Self.pad, y: Self.headerHeight + CGFloat(i) * Self.rowHeight + 3,
               width: width - 2 * Self.pad, height: 22)
    }

    private func label(_ text: String, _ font: NSFont, _ color: NSColor) -> NSTextField {
        let f = NSTextField(labelWithString: text)
        f.font = font
        f.textColor = color
        f.lineBreakMode = .byTruncatingTail
        f.cell?.usesSingleLineMode = true
        return f
    }

    private func measure(_ text: String) -> CGFloat {
        ceil((text as NSString).size(withAttributes: [.font: Self.font]).width) + 36
    }

    private func click(atY y: CGFloat) {
        let i = Int((y - Self.headerHeight) / Self.rowHeight)
        guard y >= Self.headerHeight, rows.indices.contains(i) else { return }
        selected = i
        highlight()
        onPick(i)
    }

    // ── placing (Overlay.originAtCaret, with this panel's size) ─────────────

    private func originAtCaret(_ caret: CGRect, _ w: CGFloat, _ h: CGFloat) -> NSPoint? {
        let screens = NSScreen.screens
        guard let primary = screens.first else { return nil }
        let primaryHeight = primary.frame.height
        let point = NSPoint(x: caret.minX, y: primaryHeight - caret.minY - caret.height / 2)
        guard let screen = screens.first(where: { $0.frame.contains(point) }) else { return nil }
        let f = screen.visibleFrame
        let gap: CGFloat = 6
        var y = primaryHeight - (caret.minY + caret.height) - gap - h
        if y < f.minY { y = primaryHeight - caret.minY + gap }
        y = min(max(y, f.minY), f.maxY - h)
        let x = min(max(caret.minX, f.minX), f.maxX - w)
        return NSPoint(x: x, y: y)
    }

    private func fallbackOrigin(_ w: CGFloat, _ h: CGFloat) -> NSPoint {
        let mouse = NSEvent.mouseLocation
        let screen = NSScreen.screens.first { $0.frame.contains(mouse) } ?? NSScreen.main
        let f = screen?.visibleFrame ?? NSRect(x: 0, y: 0, width: 1440, height: 900)
        return NSPoint(x: f.minX + (f.width - w) / 2, y: f.minY + (f.height - h) / 2)
    }

    /// The panel as a PNG (smoke runs; no Screen Recording needed).
    func snapshot(to url: URL) -> String {
        guard let view = window.contentView,
              let rep = view.bitmapImageRepForCachingDisplay(in: view.bounds) else {
            return "snapshot: no content view"
        }
        view.cacheDisplay(in: view.bounds, to: rep)
        let ok = (try? rep.representation(using: .png, properties: [:])?.write(to: url)) != nil
        return "number snapshot \(ok ? "saved" : "FAILED"): rows=\(rows.count) "
            + "size=\(Int(view.bounds.width))x\(Int(view.bounds.height))"
    }
}

/// Top-down, and reports clicks (without taking focus from the app). Paints
/// the dark panel only where there is no glass.
private final class PanelView: NSView {
    var onClick: (CGFloat) -> Void = { _ in }
    var fillsDark = true
    override var isFlipped: Bool { true }
    override func acceptsFirstMouse(for event: NSEvent?) -> Bool { true }
    override func draw(_ dirtyRect: NSRect) {
        guard fillsDark else { return }
        Glass.darkFill.setFill()
        bounds.fill()
    }
    override func mouseDown(with event: NSEvent) {
        onClick(convert(event.locationInWindow, from: nil).y)
    }
    // Clicks on the labels land here too.
    override func hitTest(_ point: NSPoint) -> NSView? {
        frame.contains(point) ? self : nil
    }
}
