import AppKit
import RetypeCore

/// statusbar.py: the menu-bar item — running / paused / no permission.
final class StatusBar: NSObject {
    enum State { case running, paused, noPermission }

    static let accessibilityURL =
        "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility"
    /// Posted by `retype --menu` (distributed, no payload).
    static let showMenuNotification = "com.user.retype.showMenu"

    private let item = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
    private(set) var state: State = .running
    private var popping = false
    private var lastPopUp: TimeInterval = -.infinity
    var onPause: (Bool) -> Void = { _ in }
    var onOpen: (String) -> Void = { _ in }
    var onQuit: () -> Void = {}

    override init() {
        super.init()
        set(.running)
        DistributedNotificationCenter.default().addObserver(
            self, selector: #selector(showMenuRequested),
            name: Notification.Name(Self.showMenuNotification), object: nil,
            suspensionBehavior: .deliverImmediately)
    }

    /// `retype --menu`: the same menu at the pointer, for when macOS hides the menu-bar
    /// item (no room beside the notch). Nothing is read from the notification.
    @objc private func showMenuRequested() { popUpAtPointer() }

    /// The menu at the pointer (`retype --menu`, or the app opened again while it runs).
    func popUpAtPointer() {
        // Any local process can post this: one menu at a time, at most one every 2 s,
        // so repeated posts cannot keep taking focus.
        let now = ProcessInfo.processInfo.systemUptime
        guard !popping, now - lastPopUp >= 2, let menu = item.menu else { return }
        popping = true
        defer { popping = false; lastPopUp = ProcessInfo.processInfo.systemUptime }
        Log.info("menu opened at the pointer")
        NSApp.activate(ignoringOtherApps: true)
        menu.popUp(positioning: nil, at: NSEvent.mouseLocation, in: nil)
    }

    func set(_ state: State) {
        self.state = state
        render()
        let menu = NSMenu()
        menu.autoenablesItems = false
        let header = NSMenuItem(title: Self.stateText(state), action: nil, keyEquivalent: "")
        header.isEnabled = false
        menu.addItem(header)
        menu.addItem(.separator())
        for title in Self.menuTitles(state) {
            if title == "Quit" { menu.addItem(.separator()) }
            let entry = NSMenuItem(title: title, action: #selector(menuAction(_:)),
                                   keyEquivalent: "")
            entry.target = self
            menu.addItem(entry)
        }
        item.menu = menu
    }

    static func stateText(_ state: State) -> String {
        switch state {
        case .running: return "Retype: running"
        case .paused: return "Retype: paused"
        case .noPermission: return "Retype: needs Accessibility permission"
        }
    }

    static func menuTitles(_ state: State) -> [String] {
        var titles = [state == .noPermission ? "Open Accessibility Settings…"
                      : (state == .paused ? "Resume" : "Pause")]
        titles += ["Swap History…", "My Words…", "Number Languages…", "Open Log", "Quit"]
        return titles
    }

    private func render() {
        guard let button = item.button else { return }
        let symbol = state == .noPermission ? "exclamationmark.triangle" : "keyboard"
        if let image = NSImage(systemSymbolName: symbol, accessibilityDescription: "Retype") {
            image.isTemplate = true
            button.image = image
            button.title = ""
        } else {
            button.image = nil
            button.title = state == .paused ? "ก⇄A ⏸" : (state == .noPermission ? "ก⇄A ⚠" : "ก⇄A")
        }
        button.appearsDisabled = state == .paused
    }

    @objc private func menuAction(_ sender: NSMenuItem) {
        switch sender.title {
        case "Pause", "Resume":
            let paused = sender.title == "Pause"
            onPause(paused)
            set(paused ? .paused : .running)
        case "Swap History…": onOpen("history")
        case "My Words…": onOpen("dictionary")
        case "Number Languages…": onOpen("numbers")
        case "Open Accessibility Settings…":
            if let url = URL(string: Self.accessibilityURL) { NSWorkspace.shared.open(url) }
        case "Open Log": NSWorkspace.shared.open(Paths.logFile)
        case "Quit":
            onQuit()
            NSApp.terminate(nil)
        default: break
        }
    }
}

