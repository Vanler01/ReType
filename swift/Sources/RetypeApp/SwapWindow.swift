import AppKit
import RetypeCore

/// panel.py: the window behind "Swap History…" and "My Words…" — and, Swift only
/// (0.8.0), "Number Languages…": which languages Ctrl+Opt+N shows, in what order.
///
/// An ordinary, activating window (v0.7.1): opening it makes Retype a regular
/// app — Dock icon, Cmd+Tab, the input-source key works in its field — and
/// closing it goes back to menu-bar-only. A small main menu makes Cmd+C/V/X/A/Z
/// and Cmd+W work in the text field.
final class SwapWindow: NSObject, NSWindowDelegate, NSTextFieldDelegate {
    static let history = "history", dictionary = "dictionary", numbers = "numbers"
    private static let w: CGFloat = 620, h: CGFloat = 460
    /// History has four buttons per row, so it needs more width than My Words.
    private static let minW: CGFloat = 460, historyMinW: CGFloat = 600, minH: CGFloat = 280
    /// Rows are tall enough for Thai marks above and below the line (v0.7.8).
    private static let rowHeight: CGFloat = 38, pad: CGFloat = 12, maxRows = 60
    private static let gap: CGFloat = 10

    var entries: () -> [[String: Any]] = { [] }
    var words: () -> [[String: Any]] = { [] }
    var addWord: (String, Bool) -> PersonalStore.AddResult? = { _, _ in nil }
    var removeWord: (String) -> Void = { _ in }
    var neverSuggest: (String, String) -> Void = { _, _ in }
    var clearHistory: () -> Void = {}
    var numberChoices: () -> [NumberWords.Choice] = { [] }
    var saveNumberChoices: ([NumberWords.Choice]) -> Bool = { _ in false }
    var numberHotkey: () -> Engine.Hotkey = { .numbersDefault }
    var saveNumberHotkey: (Engine.Hotkey) -> Bool = { _ in false }
    var copy: (String) -> Void = { text in
        NSPasteboard.general.clearContents()
        NSPasteboard.general.setString(text, forType: .string)
    }

    private var mode = history
    private var message = ""
    private var pendingWord = ""
    private let window: NSWindow
    private let search = NSTextField()
    private let scroll = NSScrollView()
    private let status = NSTextField()
    private var footer: [NSButton] = []
    private var shown: [Row] = []
    private var actions: [ObjectIdentifier: () -> Void] = [:]
    private let menu: NSMenu
    /// Number Languages only: the popup's key, and the buttons that change it.
    private let hotkeyLabel = NSTextField()
    private var hotkeyButtons: [NSButton] = []
    private var keyMonitor: Any?

    override init() {
        let screen = NSScreen.main?.frame ?? NSRect(x: 0, y: 0, width: Self.w, height: Self.h)
        window = NSWindow(contentRect: NSRect(x: (screen.width - Self.w) / 2,
                                              y: (screen.height - Self.h) / 2,
                                              width: Self.w, height: Self.h),
                          styleMask: [.titled, .closable, .miniaturizable, .resizable],
                          backing: .buffered, defer: false)
        menu = Self.mainMenu()
        super.init()
        window.title = "Retype"
        window.isReleasedWhenClosed = false
        window.delegate = self
        window.contentMinSize = NSSize(width: Self.minW, height: Self.minH)
        // Everything follows the window: the field and the status line stretch
        // sideways, the list takes all the height in between (v0.7.8).
        search.frame = NSRect(x: Self.pad, y: Self.h - 40, width: Self.w - 2 * Self.pad, height: 24)
        search.autoresizingMask = [.width, .minYMargin]
        search.delegate = self
        scroll.frame = NSRect(x: Self.pad, y: 46, width: Self.w - 2 * Self.pad, height: Self.h - 100)
        scroll.autoresizingMask = [.width, .height]
        scroll.hasVerticalScroller = true
        scroll.autohidesScrollers = true
        scroll.drawsBackground = false
        status.frame = NSRect(x: Self.pad, y: 14, width: Self.w - 2 * Self.pad - 120, height: 20)
        status.autoresizingMask = [.width, .maxYMargin]
        status.lineBreakMode = .byTruncatingTail
        status.cell?.usesSingleLineMode = true
        for label in [status] {
            label.isBezeled = false
            label.drawsBackground = false
            label.isEditable = false
            label.isSelectable = false
            label.font = .systemFont(ofSize: 11)
            label.textColor = .secondaryLabelColor
        }
        window.contentView?.addSubview(search)
        window.contentView?.addSubview(scroll)
        window.contentView?.addSubview(status)
        hotkeyLabel.isBezeled = false
        hotkeyLabel.drawsBackground = false
        hotkeyLabel.isEditable = false
        hotkeyLabel.isSelectable = false
        hotkeyLabel.font = .systemFont(ofSize: 13)
        hotkeyLabel.frame = NSRect(x: Self.pad + 4, y: Self.h - 38, width: 220, height: 20)
        hotkeyLabel.autoresizingMask = [.minYMargin]
        window.contentView?.addSubview(hotkeyLabel)
        var x = Self.pad + 228
        for (title, w, action) in [("Change…", CGFloat(150), #selector(changeHotkey)),
                                   ("Reset", CGFloat(70), #selector(resetHotkey))] {
            let b = NSButton(frame: NSRect(x: x, y: Self.h - 41, width: w, height: 26))
            b.title = title
            b.bezelStyle = .rounded
            b.font = .systemFont(ofSize: 13)
            b.target = self
            b.action = action
            b.autoresizingMask = [.minYMargin]
            window.contentView?.addSubview(b)
            hotkeyButtons.append(b)
            x += w + 4
        }
        // Restores the last size and place (saved by AppKit on every change).
        window.setFrameAutosaveName("RetypeSwapWindow")
    }

    private static func mainMenu() -> NSMenu {
        let bar = NSMenu()
        let sections: [(String, [(String, Selector, String)?])] = [
            ("Retype", [("Hide Retype", #selector(NSApplication.hide(_:)), "h")]),
            ("Edit", [("Undo", Selector(("undo:")), "z"), ("Redo", Selector(("redo:")), "Z"), nil,
                      ("Cut", #selector(NSText.cut(_:)), "x"),
                      ("Copy", #selector(NSText.copy(_:)), "c"),
                      ("Paste", #selector(NSText.paste(_:)), "v"),
                      ("Select All", #selector(NSText.selectAll(_:)), "a")]),
            ("Window", [("Minimize", #selector(NSWindow.performMiniaturize(_:)), "m"),
                        ("Close", #selector(NSWindow.performClose(_:)), "w")]),
        ]
        for (title, items) in sections {
            let sub = NSMenu(title: title)
            for item in items {
                guard let (name, action, key) = item else { sub.addItem(.separator()); continue }
                sub.addItem(withTitle: name, action: action, keyEquivalent: key)
            }
            let holder = NSMenuItem()
            holder.submenu = sub
            bar.addItem(holder)
        }
        return bar
    }

    // ── public ──────────────────────────────────────────────────────────────

    var visible: Bool { window.isVisible }

    /// While the user is typing into this window — not merely open behind another app.
    var focused: Bool { visible && window.isKeyWindow && NSApp.isActive }

    func show(_ mode: String) {
        self.mode = mode
        message = ""
        pendingWord = ""
        search.stringValue = ""
        search.placeholderString = mode == Self.history ? "type to search…" : "type a word, then Add"
        search.isHidden = mode == Self.numbers
        stopRecording()
        hotkeyLabel.isHidden = mode != Self.numbers
        for b in hotkeyButtons { b.isHidden = mode != Self.numbers }
        window.title = mode == Self.history ? "Swap History"
            : (mode == Self.numbers ? "Number Languages" : "My Words")
        window.contentMinSize = NSSize(width: mode == Self.dictionary ? Self.minW : Self.historyMinW,
                                       height: Self.minH)
        if let content = window.contentView?.bounds.size,
           content.width < window.contentMinSize.width {
            resize(to: NSSize(width: window.contentMinSize.width, height: content.height))
        }
        refresh()
        NSApp.setActivationPolicy(.regular)
        NSApp.mainMenu = menu
        window.makeKeyAndOrderFront(nil)
        if mode != Self.numbers { window.makeFirstResponder(search) }
        // Number Languages has the shortcut row where the search field would be.
        if let content = window.contentView?.bounds {
            scroll.frame = NSRect(x: Self.pad, y: 46, width: content.width - 2 * Self.pad,
                                  height: content.height - 100)
        }
        // `activate()` (macOS 14+) was refused on macOS 26.7; this still works.
        NSApp.activate(ignoringOtherApps: true)
    }

    /// Content size, as a drag of the window's corner would set it (smoke runs).
    func resize(to size: NSSize) {
        var frame = window.frameRect(forContentRect: NSRect(origin: .zero, size: size))
        frame.origin = NSPoint(x: window.frame.minX, y: window.frame.maxY - frame.height)
        window.setFrame(frame, display: true)
    }

    /// Writes the window's content as a PNG; returns a one-line report (smoke runs).
    func snapshot(to url: URL) -> String {
        window.contentView?.layoutSubtreeIfNeeded()
        window.display()
        guard let view = window.contentView,
              let rep = view.bitmapImageRepForCachingDisplay(in: view.bounds) else {
            return "snapshot: no content view"
        }
        view.cacheDisplay(in: view.bounds, to: rep)
        // The window's own background is not part of the view: paint it under the views.
        let out = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: rep.pixelsWide,
                                   pixelsHigh: rep.pixelsHigh, bitsPerSample: 8,
                                   samplesPerPixel: 4, hasAlpha: true, isPlanar: false,
                                   colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)
        if let out, let ctx = NSGraphicsContext(bitmapImageRep: out) {
            NSGraphicsContext.saveGraphicsState()
            NSGraphicsContext.current = ctx
            let all = NSRect(x: 0, y: 0, width: rep.pixelsWide, height: rep.pixelsHigh)
            view.effectiveAppearance.performAsCurrentDrawingAppearance {
                NSColor.windowBackgroundColor.setFill()
                all.fill()
            }
            rep.draw(in: all, from: .zero, operation: .sourceOver, fraction: 1,
                     respectFlipped: false, hints: nil)
            NSGraphicsContext.restoreGraphicsState()
        }
        let ok = (try? (out ?? rep).representation(using: .png, properties: [:])?
            .write(to: url)) != nil
        return "snapshot \(ok ? "saved" : "FAILED"): visible=\(window.isVisible) " +
               "content=\(Int(view.bounds.width))x\(Int(view.bounds.height)) " +
               "views=\(scroll.documentView?.subviews.count ?? 0)"
    }

    func windowWillClose(_ notification: Notification) { stopRecording(); closed() }

    /// Leaving the window ends Change… (a later key here should not be taken).
    func windowDidResignKey(_ notification: Notification) {
        guard keyMonitor != nil else { return }
        stopRecording()
        refresh()
    }

    // Columns are sized for the window's width: lay out again once a resize ends
    // (during a drag the views stretch on their own).
    func windowDidEndLiveResize(_ notification: Notification) { relayout() }

    func windowDidResize(_ notification: Notification) {
        if !window.inLiveResize { relayout() }
    }

    private func relayout() {
        guard window.isVisible else { return }
        let top = scroll.documentVisibleRect.origin
        let status = self.status.stringValue
        render(shown)
        scroll.contentView.scroll(to: top)
        self.status.stringValue = status
        self.status.toolTip = status
    }

    private func closed() { NSApp.setActivationPolicy(.accessory) }

    func controlTextDidChange(_ obj: Notification) { refresh() }

    // ── rendering ───────────────────────────────────────────────────────────

    /// `left` keeps its full width; `detail` (may be empty) takes the room that
    /// is left and truncates at its tail, full text in the tooltip.
    private typealias Row = (left: String, detail: String, right: String,
                             buttons: [(String, () -> Void)])

    func refresh() {
        let query = search.stringValue
        let rows = mode == Self.history ? historyRows(query)
            : (mode == Self.numbers ? numberRows() : dictionaryRows(query))
        render(rows)
        renderFooter()
        if mode == Self.numbers { showHotkey() }
    }

    private static let dateFormat: DateFormatter = {
        let f = DateFormatter()
        f.dateFormat = "dd MMM HH:mm"
        return f
    }()

    private func historyRows(_ query: String) -> [Row] {
        let all = entries()
        let matching = HistoryStore.filter(all, query)
        let rows: [Row] = matching.prefix(Self.maxRows).map { e in
            let typed = e["typed"] as? String ?? "", suggested = e["suggested"] as? String ?? ""
            let arrow = (e["action"] as? String) == "accepted" ? "→" : "✕"
            let when = Self.dateFormat.string(from: Date(timeIntervalSince1970:
                                                    TimeInterval(e["ts"] as? Int ?? 0)))
            let mode = e["mode"] as? String ?? ""
            return ("\(typed)  \(arrow)  \(suggested)", "", when, [
                ("Copy", { [weak self] in self?.copyText(suggested) }),
                ("Copy typed", { [weak self] in self?.copyText(typed) }),
                ("Add word", { [weak self] in self?.add(suggested) }),
                ("Never", { [weak self] in self?.never(typed, mode) }),
            ])
        }
        if message.isEmpty { message = "\(rows.count) of \(all.count) swaps" }
        return rows
    }

    private func dictionaryRows(_ query: String) -> [Row] {
        let all = words()
        let rows: [Row] = all.compactMap { e in
            let word = e["word"] as? String ?? ""
            if !query.isEmpty && !word.lowercased().contains(query.lowercased()) { return nil }
            let twins = (e["twins"] as? [String] ?? []).joined(separator: ", ")
            let side = (e["lang"] as? String) == PersonalIndex.thai ? "ไทย" : "latin"
            return (word, "typed as \(twins)", side,
                    [("Remove", { [weak self] in self?.remove(word) })])
        }
        if message.isEmpty { message = "\(all.count) word(s)" }
        return rows
    }

    /// Top to bottom = the popup's order. Remove takes a language off the list
    /// (Add… brings it back); Off keeps its place.
    private func numberRows() -> [Row] {
        let list = numberChoices()
        let rows: [Row] = list.enumerated().map { i, c in
            let name = NumberWords.language(c.code)?.name ?? c.code
            let sample = NumberWords.spell("920", lang: c.code) ?? ""
            return ("\(c.code)   \(name)", "920 → \(sample)", c.on ? "on" : "off", [
                ("↑", { [weak self] in self?.moveNumber(i, -1) }),
                ("↓", { [weak self] in self?.moveNumber(i, 1) }),
                ("On/Off", { [weak self] in
                    self?.editNumbers { if $0.indices.contains(i) { $0[i].on.toggle() } } }),
                ("Remove", { [weak self] in
                    self?.editNumbers { if $0.indices.contains(i) { $0.remove(at: i) } } }),
            ])
        }
        if message.isEmpty {
            message = "\(list.filter(\.on).count) of \(list.count) on · top = first in the popup"
        }
        return rows
    }

    // ── the numbers popup's shortcut ────────────────────────────────────────

    private func showHotkey() {
        hotkeyLabel.stringValue = "Popup shortcut:  \(numberHotkey().symbol)"
        hotkeyButtons.first?.title = keyMonitor == nil ? "Change…" : "Press keys… (Esc)"
        hotkeyButtons.last?.isEnabled = keyMonitor == nil && numberHotkey() != .numbersDefault
    }

    /// Change…: the next key pressed in this window becomes the shortcut. Retype's
    /// own tap ignores keys while this window is in front, so the old shortcut
    /// cannot fire meanwhile. Esc cancels.
    @objc private func changeHotkey() {
        if keyMonitor != nil { stopRecording(); refresh(); return }
        keyMonitor = NSEvent.addLocalMonitorForEvents(matching: .keyDown) { [weak self] event in
            guard let self, event.window === self.window else { return event }
            // Cmd+W / Cmd+Q and other plain Cmd shortcuts keep working.
            let m = event.modifierFlags.intersection([.control, .option, .shift, .command])
            if m == .command || m == [.command, .shift] { return event }
            self.recorded(event)
            return nil
        }
        message = "hold Ctrl (or Cmd+Opt) and press a key · Esc cancels"
        refresh()
    }

    private func recorded(_ event: NSEvent) {
        stopRecording()
        let m = event.modifierFlags
        if event.keyCode == 53 && m.intersection([.control, .option, .command, .shift]).isEmpty {
            message = "not changed"
            refresh()
            return
        }
        var flags: Engine.Flags = []
        if m.contains(.control) { flags.insert(.control) }
        if m.contains(.option) { flags.insert(.option) }
        if m.contains(.shift) { flags.insert(.shift) }
        if m.contains(.command) { flags.insert(.command) }
        setHotkey(Engine.Hotkey(keycode: Int(event.keyCode), flags: flags))
    }

    @objc private func resetHotkey() {
        stopRecording()
        setHotkey(.numbersDefault)
    }

    private func setHotkey(_ key: Engine.Hotkey) {
        if let problem = key.problem {
            message = "not changed: \(key.symbol) — \(problem)"
        } else if saveNumberHotkey(key) {
            message = "popup shortcut is now \(key.symbol)"
        } else {
            message = "could not save — see Open Log"
        }
        refresh()
    }

    private func stopRecording() {
        if let keyMonitor { NSEvent.removeMonitor(keyMonitor) }
        keyMonitor = nil
    }

    /// Smoke runs: what a press of these keys in Change… would do.
    func recordHotkeyForSmoke(_ key: Engine.Hotkey) { setHotkey(key) }

    private func moveNumber(_ i: Int, _ delta: Int) {
        let j = i + delta
        editNumbers { list in
            guard list.indices.contains(i), list.indices.contains(j) else { return }
            list.swapAt(i, j)
        }
    }

    private func editNumbers(_ change: (inout [NumberWords.Choice]) -> Void) {
        var list = numberChoices()
        change(&list)
        if !saveNumberChoices(list) { message = "could not save — see Open Log" }
        refresh()
    }

    /// Add…: the languages not on the list, as a menu at the pointer.
    private func addNumberLanguage() {
        let have = Set(numberChoices().map(\.code))
        let missing = NumberWords.languages.filter { !have.contains($0.code) }
        guard !missing.isEmpty else { message = "every language is on the list"; refresh(); return }
        let menu = NSMenu()
        for lang in missing {
            let item = NSMenuItem(title: "\(lang.code)   \(lang.name)",
                                  action: #selector(addNumberItem(_:)), keyEquivalent: "")
            item.target = self
            item.representedObject = lang.code
            menu.addItem(item)
        }
        menu.popUp(positioning: nil, at: NSEvent.mouseLocation, in: nil)
    }

    @objc private func addNumberItem(_ sender: NSMenuItem) {
        guard let code = sender.representedObject as? String else { return }
        editNumbers { $0.append(NumberWords.Choice(code: code, on: true)) }
    }

    private func label(_ text: String, _ frame: NSRect, _ size: CGFloat) -> NSTextField {
        let field = NSTextField(frame: frame)
        field.stringValue = text
        field.isBezeled = false
        field.drawsBackground = false
        field.isEditable = false
        field.isSelectable = true
        field.font = .systemFont(ofSize: size)
        field.lineBreakMode = .byTruncatingTail
        field.cell?.usesSingleLineMode = true
        field.cell?.truncatesLastVisibleLine = true
        return field
    }

    /// A label as tall as its text needs (Thai marks included), centred in `row`.
    private func rowLabel(_ text: String, x: CGFloat, width: CGFloat, row: CGFloat,
                          size: CGFloat, color: NSColor = .labelColor) -> NSTextField {
        let field = label(text, .zero, size)
        field.textColor = color
        let h = max(ceil(field.cell?.cellSize.height ?? 20), 20) + 2
        field.frame = NSRect(x: x, y: row + (Self.rowHeight - h) / 2, width: width, height: h)
        if field.cell.map({ $0.cellSize.width > width }) ?? false { field.toolTip = text }
        return field
    }

    private func button(_ title: String, _ frame: NSRect, _ action: @escaping () -> Void,
                        fontSize: CGFloat = 11) -> NSButton {
        let b = NSButton(frame: frame)
        b.title = title
        b.bezelStyle = .rounded
        b.font = .systemFont(ofSize: fontSize)
        b.target = self
        b.action = #selector(fire(_:))
        actions[ObjectIdentifier(b)] = action
        return b
    }

    @objc private func fire(_ sender: NSButton) { actions[ObjectIdentifier(sender)]?() }

    private func render(_ rows: [Row]) {
        shown = rows
        actions = actions.filter { id, _ in footer.contains { ObjectIdentifier($0) == id } }
        let width = scroll.contentSize.width
        let doc = FlippedView(frame: NSRect(x: 0, y: 0, width: width,
                                            height: CGFloat(rows.count) * Self.rowHeight))
        doc.autoresizingMask = [.width]   // follows the window's width
        // Right side, pinned to the trailing edge: tag, then the buttons.
        // Each button column as wide as its title; the tag as wide as its longest text.
        let titles = rows.first?.buttons.map(\.0) ?? []
        let buttonWs = titles.map { measure($0, 11) + 24 }
        let buttonsW = buttonWs.reduce(0) { $0 + $1 + 4 }
        let tagW = min(rows.map { measure($0.right, 11) }.max() ?? 0, 110)
        let tagX = width - buttonsW - tagW - Self.gap
        // Left column: as wide as the widest entry, but leaves `detail` room to show.
        let flex = tagX - Self.gap - 4
        let anyDetail = rows.contains { !$0.detail.isEmpty }
        let leftW = anyDetail
            ? min(rows.map { measure($0.left, 13) }.max() ?? 0, flex * 0.4) : flex
        for (i, row) in rows.enumerated() {
            let y = CGFloat(i) * Self.rowHeight
            doc.addSubview(rowLabel(row.left, x: 4, width: leftW, row: y, size: 13))
            if anyDetail {
                let x = 4 + leftW + Self.gap
                let detail = rowLabel(row.detail, x: x, width: tagX - Self.gap - x, row: y,
                                      size: 13, color: .secondaryLabelColor)
                detail.toolTip = row.detail.isEmpty ? nil : row.detail
                detail.autoresizingMask = [.width]
                doc.addSubview(detail)
            }
            let tag = rowLabel(row.right, x: tagX, width: tagW, row: y + 2, size: 11,
                               color: .secondaryLabelColor)   // +2: on the 13 pt baseline
            tag.autoresizingMask = [.minXMargin]
            doc.addSubview(tag)
            var x = width - buttonsW
            for ((title, action), w) in zip(row.buttons, buttonWs) {
                let b = button(title, NSRect(x: x, y: y + (Self.rowHeight - 24) / 2,
                                             width: w, height: 24), action)
                b.autoresizingMask = [.minXMargin]
                doc.addSubview(b)
                x += w + 4
            }
        }
        scroll.documentView = doc
        scroll.contentView.scroll(to: .zero)
        status.stringValue = message
        status.toolTip = message
        message = ""
    }

    private func measure(_ text: String, _ size: CGFloat) -> CGFloat {
        ceil((text as NSString).size(withAttributes: [.font: NSFont.systemFont(ofSize: size)])
            .width) + 6
    }

    private func renderFooter() {
        for b in footer {
            actions[ObjectIdentifier(b)] = nil
            b.removeFromSuperview()
        }
        footer = []
        let items: [(String, () -> Void)] = mode == Self.history
            ? [("Clear all", { [weak self] in self?.clear() })]
            : (mode == Self.numbers ? [("Add…", { [weak self] in self?.addNumberLanguage() })]
               : [("Add", { [weak self] in self?.addTyped() })])
        var x = (window.contentView?.bounds.width ?? Self.w) - Self.pad - 100
        for (title, action) in items {
            let b = button(title, NSRect(x: x, y: 10, width: 100, height: 26), action, fontSize: 13)
            b.autoresizingMask = [.minXMargin, .maxYMargin]
            window.contentView?.addSubview(b)
            footer.append(b)
            x -= 104
        }
    }

    // ── actions ─────────────────────────────────────────────────────────────

    private func copyText(_ text: String) { copy(text); message = "copied"; refresh() }

    private func never(_ word: String, _ mode: String) {
        neverSuggest(word, mode)
        message = "will not be suggested again"
        refresh()
    }

    private func remove(_ word: String) { removeWord(word); message = "removed"; refresh() }

    private func addTyped() { add(search.stringValue.trimmingCharacters(in: .whitespaces)) }

    private func add(_ word: String) {
        guard !word.isEmpty else { message = "type a word first"; refresh(); return }
        let force = word == pendingWord
        guard let result = addWord(word, force) else { return }
        if result.added {
            message = "added \(result.word) → \(result.twins.joined(separator: ", "))"
            if let warning = result.warnings.first {
                message += "  (note: \(warning) is also a Thai word)"
            }
            pendingWord = ""
            search.stringValue = ""
        } else if !result.conflicts.isEmpty {
            pendingWord = word
            message = "\(word) is typed as \(result.conflicts.joined(separator: ", ")), " +
                      "an everyday word — click Add again to add it anyway"
        } else {
            pendingWord = ""
            message = "not added: \(result.reason)"
        }
        refresh()
    }

    private func clear() { clearHistory(); message = "history cleared"; refresh() }
}

/// Top-down document view: row 0 at the top, a short list sits at the top.
private final class FlippedView: NSView {
    override var isFlipped: Bool { true }
}
