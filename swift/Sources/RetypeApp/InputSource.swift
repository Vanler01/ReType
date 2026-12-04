import Carbon
import Foundation

/// inputsource.py: the active keyboard layout, and the layouts in the input menu.
enum InputSource {
    static let keylayoutPrefix = "com.apple.keylayout."

    private static func id(of source: TISInputSource) -> String? {
        guard let ptr = TISGetInputSourceProperty(source, kTISPropertyInputSourceID) else {
            return nil
        }
        return Unmanaged<CFString>.fromOpaque(ptr).takeUnretainedValue() as String
    }

    /// The active source id — a Copy function, released by takeRetainedValue.
    static func current() -> String? {
        guard let source = TISCopyCurrentKeyboardInputSource()?.takeRetainedValue() else {
            return nil
        }
        return id(of: source)
    }

    /// Keyboard layouts in the input menu (input methods and palettes left out).
    static func enabled() -> Set<String> {
        guard let list = TISCreateInputSourceList(nil, false)?.takeRetainedValue()
                as? [TISInputSource] else { return [] }
        return Set(list.compactMap(id(of:)).filter { $0.hasPrefix(keylayoutPrefix) })
    }

    /// Calls `onChange` on the main queue whenever the user switches layout.
    final class Watcher {
        private var observer: NSObjectProtocol?

        init(onChange: @escaping () -> Void) {
            observer = DistributedNotificationCenter.default().addObserver(
                forName: NSNotification.Name(kTISNotifySelectedKeyboardInputSourceChanged as String),
                object: nil, queue: .main) { _ in onChange() }
        }

        deinit {
            if let observer { DistributedNotificationCenter.default().removeObserver(observer) }
        }
    }
}
