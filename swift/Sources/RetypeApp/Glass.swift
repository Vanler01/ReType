import AppKit

/// Liquid Glass for the floating popups (macOS 26+); older systems keep the
/// dark panel they had before 0.8.0.
enum Glass {
    static let cornerRadius: CGFloat = 14
    static let darkFill = NSColor(red: 0.08, green: 0.08, blue: 0.08, alpha: 0.93)

    /// Makes `content` the window's content, on glass when the system has it.
    /// Returns whether it is glass (the caller picks text colours from that).
    @discardableResult
    static func install(_ content: NSView, in window: NSWindow) -> Bool {
        content.autoresizingMask = [.width, .height]
        window.isOpaque = false
        window.hasShadow = true
        if #available(macOS 26.0, *) {
            let glass = NSGlassEffectView(frame: content.frame)
            glass.cornerRadius = cornerRadius
            glass.autoresizingMask = [.width, .height]
            glass.contentView = content
            window.backgroundColor = .clear
            window.contentView = glass
            return true
        }
        window.backgroundColor = darkFill
        window.contentView = content
        return false
    }

    /// Text on the popup: system colours on glass (it follows light/dark), white on the dark panel.
    static func text(_ glass: Bool) -> NSColor { glass ? .labelColor : .white }
    static func secondary(_ glass: Bool) -> NSColor {
        glass ? .secondaryLabelColor : NSColor(white: 0.65, alpha: 1)
    }
}
