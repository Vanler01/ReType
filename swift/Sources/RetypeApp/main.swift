import AppKit
import ApplicationServices
import RetypeCore

// `--probe-access`: the fresh access check TapHost runs in a child process
// (Accessibility.freshProbe). Answer through the exit code before anything else starts.
if CommandLine.arguments.dropFirst().first == Accessibility.probeArgument {
    exit(AXIsProcessTrusted() && CGPreflightPostEventAccess() ? 0 : 1)
}

/// Another RetypeSwift (the LaunchAgent's copy) is running.
func agentCopyRunning() -> Bool {
    NSWorkspace.shared.runningApplications.contains {
        $0.processIdentifier != getpid()
            && ($0.executableURL?.path.hasSuffix(Paths.swiftExecSuffix) ?? false)
    }
}

/// Wait with the run loop turning: `runningApplications` is only refreshed by it.
func pump(_ seconds: TimeInterval) {
    RunLoop.current.run(until: Date(timeIntervalSinceNow: seconds))
}

/// Ask the running copy for its menu at the pointer.
func postShowMenu() {
    DistributedNotificationCenter.default().postNotificationName(
        Notification.Name(StatusBar.showMenuNotification), object: nil,
        userInfo: nil, deliverImmediately: true)
}

// Opened by hand (Finder, Spotlight) while a RetypeSwift LaunchAgent is installed: start
// that copy instead (a no-op if it runs), show its menu at the pointer (the menu-bar item
// may be hidden), and quit — one Retype, one data directory. An unloaded agent
// (auto-start off) refuses the kickstart, and then this copy runs as before.
if Paths.shouldHandOff(environment: ProcessInfo.processInfo.environment,
                       plist: Paths.launchAgentPlist) {
    let kick = Process()
    kick.executableURL = URL(fileURLWithPath: "/bin/launchctl")
    kick.arguments = ["kickstart", "gui/\(getuid())/com.user.retype"]
    kick.standardOutput = FileHandle.nullDevice
    kick.standardError = FileHandle.nullDevice
    let done = DispatchSemaphore(value: 0)
    kick.terminationHandler = { _ in done.signal() }
    if (try? kick.run()) != nil {
        let timedOut = done.wait(timeout: .now() + 2) == .timedOut
        if timedOut { kick.terminate() }
        // A slow kickstart is usually launchd's restart throttle (≤ 10 s after the last
        // start), not a refusal: wait for the agent copy then too. A refusal (unloaded
        // agent) or an agent that never shows up leaves this copy to run.
        let accepted = timedOut || (kick.terminationReason == .exit && kick.terminationStatus == 0)
        if accepted {
            if agentCopyRunning() {
                postShowMenu()
                pump(0.1)   // let the post leave before this process exits
                exit(0)
            }
            for _ in 0..<110 where !agentCopyRunning() { pump(0.1) }
            if agentCopyRunning() {
                // Its observer may not be up yet: ask twice (the menu opens at most once in 2 s).
                pump(0.8)
                postShowMenu()
                pump(1.2)
                postShowMenu()
                pump(0.1)
                exit(0)
            }
        }
    }
}

// Retype, native. Menu-bar only (LSUIElement); the History / My Words window
// makes it a regular app while it is open.
let app = NSApplication.shared
app.setActivationPolicy(.accessory)
let daemon = Daemon(dataDir: Paths.dataDirectory())
// RETYPE_SMOKE=<seconds>: start everything, never show the permission prompt,
// report and quit — a start-up check that needs nobody at the keyboard.
if let seconds = ProcessInfo.processInfo.environment["RETYPE_SMOKE"].flatMap(Double.init) {
    daemon.smoke = true
    DispatchQueue.main.asyncAfter(deadline: .now() + seconds) {
        print(daemon.smokeReport())
        daemon.quit()
        exit(0)
    }
}
/// Opening the app again while it runs (Finder, Spotlight, `open`) starts no new process:
/// macOS sends this copy a reopen event. Answer it with the menu at the pointer, since
/// the menu-bar item may be hidden.
final class AppDelegate: NSObject, NSApplicationDelegate {
    func applicationShouldHandleReopen(_ sender: NSApplication,
                                       hasVisibleWindows flag: Bool) -> Bool {
        daemon.statusBar.popUpAtPointer()
        return false
    }
}
let appDelegate = AppDelegate()
app.delegate = appDelegate
daemon.start()
// RETYPE_SMOKE_WINDOW=history|dictionary|numbers[:WxH] (smoke runs only): open that window at a
// given size, for a screenshot of its layout without clicking the menu.
if daemon.smoke, let spec = ProcessInfo.processInfo.environment["RETYPE_SMOKE_WINDOW"] {
    let parts = spec.split(separator: ":").map(String.init)
    let size = parts.count > 1 ? parts[1].split(separator: "x").compactMap { Double($0) } : []
    DispatchQueue.main.asyncAfter(deadline: .now() + 0.5) { daemon.window.show(parts[0]) }
    DispatchQueue.main.asyncAfter(deadline: .now() + 1.5) {
        daemon.window.show(parts[0])   // drops keys that landed in its field meanwhile
        // Drawn at the saved size first, then resized: the snapshot shows the relayout.
        if size.count == 2 { daemon.window.resize(to: NSSize(width: size[0], height: size[1])) }
        // RETYPE_SMOKE_HOTKEY=<keycode>:<mods,…> (Number Languages): as if those keys were
        // pressed after Change… — mods are control, option, shift, command.
        if let spec = ProcessInfo.processInfo.environment["RETYPE_SMOKE_HOTKEY"] {
            let p = spec.split(separator: ":", omittingEmptySubsequences: false).map(String.init)
            var flags: Engine.Flags = []
            for m in (p.count > 1 ? p[1] : "").split(separator: ",") {
                switch m {
                case "control": flags.insert(.control)
                case "option": flags.insert(.option)
                case "shift": flags.insert(.shift)
                case "command": flags.insert(.command)
                default: break
                }
            }
            daemon.window.recordHotkeyForSmoke(Engine.Hotkey(keycode: Int(p[0]) ?? -1, flags: flags))
        }
        // …and RETYPE_SMOKE_WINDOW_PNG=<path>: save what the window draws (no Screen
        // Recording permission needed).
        if let png = ProcessInfo.processInfo.environment["RETYPE_SMOKE_WINDOW_PNG"] {
            print(daemon.window.snapshot(to: URL(fileURLWithPath: png)))
        }
    }
}
// RETYPE_SMOKE_NUMBERS=<value>[:baht] (smoke runs only): open the Ctrl+Opt+N popup for that
// value, as if it were selected; RETYPE_SMOKE_NUMBERS_PNG=<path> saves what it draws.
if daemon.smoke, let spec = ProcessInfo.processInfo.environment["RETYPE_SMOKE_NUMBERS"] {
    DispatchQueue.main.asyncAfter(deadline: .now() + 1.0) {
        let parts = spec.split(separator: ":", omittingEmptySubsequences: false).map(String.init)
        daemon.openNumbers(typed: "", selection: parts[0])
        if parts.count > 1, parts[1] == "baht" { daemon.toggleNumbersFinancialForSmoke() }
        if let png = ProcessInfo.processInfo.environment["RETYPE_SMOKE_NUMBERS_PNG"] {
            print(daemon.numberPanel.snapshot(to: URL(fileURLWithPath: png)))
        }
    }
}
// Opened by hand and running on its own (no LaunchAgent to hand off to): show the menu,
// as a hand-off would — but not while macOS asks for Accessibility (its prompt comes first).
if Paths.startedByHand(environment: ProcessInfo.processInfo.environment),
   Accessibility.trusted {
    DispatchQueue.main.asyncAfter(deadline: .now() + 0.5) { daemon.statusBar.popUpAtPointer() }
}
atexit {
    daemon.quit()
}
app.run()
