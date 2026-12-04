# INTERFACES — v0.7.5 "the event tap must never freeze the machine"

Contract for the three parallel agents of this fix. Signatures here are fixed;
an agent that thinks one is wrong follows it and reports.

## Why (what was observed, 2026-10-10)

1. **Revoke while running.** RetypeSwift had Accessibility; the user unchecked
   it in System Settings to re-grant it. At that moment the whole machine
   stopped taking input: the pointer moved, but no click, no key, no shortcut
   worked; only the power button did. A forced restart recovered it.
   This matches reports on Apple's developer forums: revoking Accessibility
   while an *active* (`.defaultTap`) session tap exists can freeze keyboard and
   mouse-button input system-wide, with no `tapDisabled*` event first; a
   *listen-only* tap avoids it; `AXIsProcessTrusted()` may stay `true` when the
   app is *removed* (−) from the list instead of unchecked.
2. **Lag right after the grant (16:07).** The first keystrokes after the tap
   came up were slow: the callback asks NSSpellChecker cold (fr/de
   dictionaries load on the first call — `NSSpellServer … timed out` in
   `retype.launchd.log` since 2 Oct) while every key and click waits on it.

Before this fix the daemon never noticed a revocation (`retype.log` has
nothing between 16:07 "tap installed" and the reboot), re-enabled a disabled
tap unconditionally, and swallowed mouse clicks through the same active tap.

## Rules this fix introduces

- **R1 — Mouse is listen-only.** Mouse-button events go to a second tap
  created with `.listenOnly`. Only `keyDown` stays on the active tap (Space /
  Enter accept must be swallowed).
- **R2 — Drop first, ask later.** Any sign that Accessibility changed — the
  `com.apple.accessibility.api` distributed notification, or a failed access
  probe — tears both taps down *immediately*. Reinstalling waits for a probe
  that passes after a settle delay.
- **R3 — Probe every second.** A 1 s main-run-loop timer probes access
  (`CGPreflightListenEventAccess() && CGPreflightPostEventAccess() &&
  AXIsProcessTrusted()`) while installed *and* while waiting, so a grant is
  picked up within ~1 s (was 30 s) and a revoke within ~1 s even if the
  notification never comes.
- **R4 — Re-enable only when allowed.** A `tapDisabledByTimeout/UserInput`
  re-enables the tap only if access still probes OK and fewer than
  `TapGuard.disableBurstLimit` disables happened inside
  `TapGuard.disableBurstWindow`; otherwise tear down and cool off.
- **R5 — Nothing cold in the callback.** The spell checker is warmed for every
  turned-on language *before* the tap is installed, and again when the
  language list changes — with the taps suspended (`tapEnable(false)`) while
  it warms, so keystrokes pass through untouched instead of waiting.
- **R6 — Count slow callbacks.** The callback measures its own duration; any
  run over `Daemon.slowCallbackMs` (50 ms) increments a counter that the 5 s
  poll logs (count and max ms only — never a key, never a word) and resets.
- Logging stays `Log.info/warning` with counts and states only.

## Agent A — `tapguard` (pure logic, RetypeCore)

Files: `swift/Sources/RetypeCore/TapGuard.swift`,
`swift/Tests/RetypeCoreTests/TapGuardTests.swift`. Foundation only.

```swift
public struct TapAccess: Equatable, Sendable {
    public var listen: Bool      // CGPreflightListenEventAccess()
    public var post: Bool        // CGPreflightPostEventAccess()
    public var trusted: Bool     // AXIsProcessTrusted()
    public init(listen: Bool, post: Bool, trusted: Bool)
    public var ok: Bool { get }  // all three
    public static let granted: TapAccess   // all true (tests, smoke)
    public static let denied: TapAccess    // all false
}

public enum TapAction: Equatable, Sendable {
    case none
    case install    // host: create both taps, then call didInstall(_:)
    case teardown   // host: disable + invalidate both taps, remove sources, then didTeardown()
    case reenable   // host: tapEnable(true) on the key tap
}

public struct TapGuard: Sendable {
    public static let disableBurstLimit = 3                  // disables …
    public static let disableBurstWindow: TimeInterval = 10  // … within this many seconds
    public static let settleDelay: TimeInterval = 2          // after a change notification
    public static let cooldown: TimeInterval = 30            // after a burst teardown

    public private(set) var installed: Bool                  // starts false
    public init()

    /// 1 s timer tick, and the start-up check. `now` = monotonic seconds.
    public mutating func onProbe(_ access: TapAccess, now: TimeInterval) -> TapAction
    /// The `com.apple.accessibility.api` distributed notification.
    public mutating func onAccessibilityChanged(now: TimeInterval) -> TapAction
    /// The tap reported tapDisabledByTimeout / tapDisabledByUserInput.
    public mutating func onTapDisabled(_ access: TapAccess, now: TimeInterval) -> TapAction
    /// Host reports the result of an `.install`.
    public mutating func didInstall(_ ok: Bool, now: TimeInterval)
    /// Host reports a `.teardown` finished.
    public mutating func didTeardown()
}
```

Decision table (all of it must be covered by tests):

| state | event | result |
|---|---|---|
| not installed, not holding | `onProbe(ok)` | `.install` |
| not installed | `onProbe(!ok)` | `.none` |
| not installed, holding (now < holdUntil) | `onProbe(ok)` | `.none` |
| installed | `onProbe(ok)` | `.none` |
| installed | `onProbe(!ok)` | `.teardown` |
| installed | `onAccessibilityChanged` | `.teardown`, hold for `settleDelay` |
| not installed | `onAccessibilityChanged` | `.none`, hold for `settleDelay` |
| installed | `onTapDisabled(!ok)` | `.teardown` |
| installed | `onTapDisabled(ok)`, < limit disables in window | `.reenable` |
| installed | `onTapDisabled(ok)`, the limit-th disable in window | `.teardown`, hold for `cooldown` |
| not installed | `onTapDisabled(_)` | `.none` |

- "hold" = `holdUntil = max(holdUntil, now + delay)`; `onProbe` never installs
  before it. A hold never blocks a teardown.
- `didInstall(false)` leaves `installed == false` (next passing probe retries).
- Disables older than `disableBurstWindow` are forgotten; a teardown clears them.
- `didTeardown()` sets `installed = false`; it does not clear a hold.

## Agent B — `taphost` (AppKit/Quartz glue, RetypeApp)

Files: `swift/Sources/RetypeApp/TapHost.swift` (new),
`swift/Sources/RetypeApp/Daemon.swift`, `swift/Sources/RetypeApp/Accessibility.swift`.

```swift
// Accessibility.swift — add:
static func probe() -> TapAccess      // the three preflight calls; never prompts

// TapHost.swift
final class TapHost {
    static let probeInterval: TimeInterval = 1
    /// `handler` is the active key tap's callback body (Daemon.handle).
    init(handler: @escaping (CGEventType, CGEvent) -> Unmanaged<CGEvent>?,
         onMouseDown: @escaping () -> Void,
         onStateChange: @escaping (_ installed: Bool) -> Void)
    var installed: Bool { get }
    /// Probe now, install if allowed, start the 1 s timer and the
    /// com.apple.accessibility.api observer. `probe` is injectable for smoke.
    func start(probe: @escaping () -> TapAccess = Accessibility.probe)
    /// Run `body` with the key tap disabled (events pass untouched), then re-enable.
    func suspended(_ body: () -> Void)
    /// Called by Daemon.handle for .tapDisabledByTimeout / .tapDisabledByUserInput.
    func tapDisabled()
    func stop()                            // teardown + stop timer + remove observer
}
```

- Owns a `TapGuard` and does exactly what its actions say. Time source:
  `ProcessInfo.processInfo.systemUptime`.
- Key tap: `.cgSessionEventTap`, `.headInsertEventTap`, `.defaultTap`,
  mask = `keyDown` only. Mouse tap: same location, `.listenOnly`, mask =
  left/right/other mouse down; its callback calls `onMouseDown()` and returns
  the event.
- Teardown order per tap: `CGEvent.tapEnable(false)` →
  `CFRunLoopRemoveSource(main, source, .commonModes)` → `CFMachPortInvalidate`
  → drop references. Must be safe to call twice and on a half-installed pair
  (key tap created, mouse tap failed → tear the key tap down, report false).
- Distributed observer: `DistributedNotificationCenter.default()` name
  `"com.apple.accessibility.api"`, `suspensionBehavior: .deliverImmediately`.
- Log on each transition only (installed / torn down: reason
  `revoked|changed|disable-burst`), never per tick.

Daemon.swift changes:
- Remove `installTap`, `retryTap`, `tap`, `permissionRetrySeconds`; use
  `TapHost`. `start()`: warm the speller (`speller.warmUp(langs:)`) **before**
  `tapHost.start()`; still call `Accessibility.requestTrust()` once when the
  first probe fails (not in smoke). `onStateChange` sets the status bar
  (`.running`/`.paused` vs `.noPermission`).
- `handle`: mouse no longer arrives here (it comes via `onMouseDown`, which
  feeds `engine.handle(.mouseDown, env)` + `perform`). `.tapDisabled*` →
  `tapHost.tapDisabled()` and still feed `engine.handle(.tapDisabled, env)`
  for its cancel/refresh effects; the `.reenableTap` effect becomes a no-op
  (TapHost decides).
- Time `handle` with `DispatchTime.now().uptimeNanoseconds`; over
  `static let slowCallbackMs = 50` → `slowCallbacks += 1`, track max. The 5 s
  poll logs `"slow tap callbacks: %d (max %d ms)"` when > 0, then resets.
- `applySettings`: when `langs` change, `speller.forget()` then
  `tapHost.suspended { speller.warmUp(langs: langs) }` (no tap yet → just warm).
- `smokeReport` reports `tap=\(tapHost.installed)`.

## Agent C — `speller` (RetypeMac + bench)

Files: `swift/Sources/RetypeMac/LiveSpeller.swift`,
`swift/Sources/retype-bench/main.swift`.

```swift
// LiveSpeller — add:
/// Load each language's dictionary now (one throwaway check per language),
/// so the first real check inside the tap callback is not the slow one.
/// Returns the milliseconds it took per language, in `langs` order.
@discardableResult public func warmUp(langs: [String]) -> [Double]
```

- Must not touch the memo cache (`known`) — results of the throwaway checks
  are not stored. Unknown language codes are harmless (NSSpellChecker returns).
- `retype-bench`: add a `--warmup` flag that, before anything else, prints
  `warmup <lang> <ms>` per language for `["en","fr","de","it"]` from a fresh
  `LiveSpeller`, then the first-call latency of `knows("bonjour","fr")` after
  warm-up, and exits 0. Without the flag the bench is unchanged.

## Out of scope (recorded, not this round)

- Password-field AX check on every keystroke (0.25 s timeout) — cache per
  focus change (`AXObserver`), next round.
- Python `main.py` has the same tap shape; Python is retired as a daemon
  (spec only), so it is not changed now.

## Round 2 changes (after review: security, code, macOS API — 2026-10-10)

Accepted findings, now part of the contract. Where this section and the text
above disagree, this section wins.

### TapGuard (agent `core2`)
- **C1 `TapAccess.ok` = `trusted && post`.** `listen` (Input Monitoring) stays
  in the struct but no longer gates the install: Retype was only ever granted
  Accessibility, and nothing asks for Input Monitoring, so requiring it could
  leave the tap down forever while the menu says "needs Accessibility".
- **C2 Backoff on failed install.** `didInstall(false, now:)` increments
  `public private(set) var installFailures: Int` and holds for
  `min(TapGuard.maxBackoff, pow(2, installFailures - 1))` seconds
  (1, 2, 4 … capped at `public static let maxBackoff: TimeInterval = 60`).
  `didInstall(true, …)` resets it to 0. A failing probe does not reset it.
- **C3 Tests the review showed missing:** the disable window boundary (a
  disable exactly `disableBurstWindow` old is forgotten); `didInstall(false)`
  backoff sequence and cap and reset; `onAccessibilityChanged` while installed
  followed by a good `onProbe` before `didTeardown` → `.none`; `ok` with
  `listen == false` is still ok.

### TapHost / Daemon (agent `host2`)
- **H1 Mouse tap first, and optional.** Create the listen-only mouse tap
  first, then the active key tap. Key tap fails → tear both down, report
  false. Mouse tap fails → carry on keyboard-only, log once per run
  ("mouse tap unavailable — clicks will not cancel a suggestion").
- **H2 Log a failed install once per failure streak** (flag reset on success).
- **H3 Key and mouse disables are separate.** Only a key-tap
  `tapDisabled*` goes through `TapGuard.onTapDisabled`; `.reenable` enables
  the key tap only. A mouse-tap disable: if `probe().ok`, re-enable the mouse
  tap only; also call `onMouseDown()` (so a pending suggestion is cancelled).
- **H4 Teardown resets the engine.** `onStateChange(false)` in Daemon also
  runs `perform(engine.cancelPending(), environment())` and hides the overlay.
- **H5 `suspended` re-probes.** Use `defer`; after `body`, re-enable only if
  still installed **and** `probe().ok`; otherwise
  `apply(guardState.onProbe(probe(), now:), reason: "revoked")`.
- **H6 Notice a silently dead key tap.** In the 1 s tick, if installed, not
  inside `suspended`, and `!CGEvent.tapIsEnabled(tap: keyTap)`, handle it as a
  key-tap disable (H3).
- **H7 Quiet stop, single start.** `stop()` tears down without the warning
  log and without touching the status bar. A second `start()` is a no-op.
- **H8 Honest reasons.** Teardown log reasons: `revoked` (probe failed),
  `changed` (notification), `disable-burst`, `disabled-revoked` (disable while
  probe fails). The start-up warning says "event taps not up yet — waiting for
  Accessibility" only when `probe().ok` is false; otherwise "event taps not up
  yet — retrying".
- **H9** A comment at the refcon: `passUnretained` is safe because the Daemon
  (a global in main.swift) owns TapHost for the life of the process and
  `stop()` invalidates both ports.

### Rejected / deferred (with reason)
- "Active key tap only while the popup is open" (macOS review #1): the Space
  that *triggers* a suggestion is itself swallowed (`Engine.swift:245`), so
  the active tap must see every Space. Needs an engine redesign — next round.
- Accessibility IPC per keystroke (#7): `inSecureContext` is already a lazy
  closure, only reached for real (non-synthetic) keys; per-focus cache stays
  on the next-round list.
- Local DoS via posting `com.apple.accessibility.api` (security L1): fail-open,
  no data exposed — accepted.
- Click→Space ordering across two taps (#8): rare, accepted, noted.

### Live revoke test (Ayrton + Blanc, after install)
Start a dead-man timer first (`sleep 45; launchctl bootout gui/501/com.user.retype`
in the background), then uncheck RetypeSwift. Expect `retype.log`
"torn down: changed" or "revoked" within ~1 s and no freeze. If it freezes,
the timer kills the daemon at 45 s — record whether input came back.
