import Foundation

extension Engine {
    /// A key plus modifiers that opens a feature (0.8.1: the numbers popup's key can
    /// be changed in Number Languages…). Key codes are US ANSI, like the rest of Engine.
    public struct Hotkey: Equatable, Sendable {
        public var keycode: Int
        public var flags: Flags

        public init(keycode: Int, flags: Flags) {
            self.keycode = keycode
            self.flags = flags.intersection(Self.modifiers)
        }

        /// Ctrl+Opt+N, as in num-to-text.
        public static let numbersDefault = Hotkey(keycode: Engine.kcN, flags: [.control, .option])
        static let modifiers: Flags = [.command, .control, .option, .shift]

        /// The keys a hotkey may use: letters, digits, punctuation, F1–F12.
        static let keyNames: [Int: String] = [
            0: "A", 1: "S", 2: "D", 3: "F", 4: "H", 5: "G", 6: "Z", 7: "X", 8: "C", 9: "V",
            11: "B", 12: "Q", 13: "W", 14: "E", 15: "R", 16: "Y", 17: "T", 18: "1", 19: "2",
            20: "3", 21: "4", 22: "6", 23: "5", 24: "=", 25: "9", 26: "7", 27: "-", 28: "8",
            29: "0", 30: "]", 31: "O", 32: "U", 33: "[", 34: "I", 35: "P", 37: "L", 38: "J",
            39: "'", 40: "K", 41: ";", 42: "\\", 43: ",", 44: "/", 45: "N", 46: "M", 47: ".",
            50: "`", 122: "F1", 120: "F2", 99: "F3", 118: "F4", 96: "F5", 97: "F6", 98: "F7",
            100: "F8", 101: "F9", 109: "F10", 103: "F11", 111: "F12",
        ]

        /// "⌃⌥N" — Apple's modifier order.
        public var symbol: String {
            var s = ""
            if flags.contains(.control) { s += "⌃" }
            if flags.contains(.option) { s += "⌥" }
            if flags.contains(.shift) { s += "⇧" }
            if flags.contains(.command) { s += "⌘" }
            return s + (Self.keyNames[keycode] ?? "key \(keycode)")
        }

        /// "Ctrl+Opt+N" — for sentences.
        public var name: String {
            var parts: [String] = []
            if flags.contains(.control) { parts.append("Ctrl") }
            if flags.contains(.option) { parts.append("Opt") }
            if flags.contains(.shift) { parts.append("Shift") }
            if flags.contains(.command) { parts.append("Cmd") }
            return (parts + [Self.keyNames[keycode] ?? "key \(keycode)"]).joined(separator: "+")
        }

        /// nil if this can be the numbers key, else why not (shown to the user).
        public var problem: String? {
            if Self.keyNames[keycode] == nil { return "use a letter, digit, punctuation or F-key" }
            // Opt / Opt+Shift alone type characters (Opt+N is the ˜ dead key);
            // Cmd / Cmd+Shift alone are app shortcuts.
            if !flags.contains(.control) && !(flags.contains(.command) && flags.contains(.option)) {
                return "hold Ctrl (or Cmd+Opt) with the key"
            }
            // Ctrl+letter alone is a text-editing or terminal key (Ctrl+A, Ctrl+C…).
            if flags == [.control] && !(Self.keyNames[keycode] ?? "").hasPrefix("F") {
                return "add Opt, Shift or Cmd to Ctrl"
            }
            let ctrlOpt = flags.contains(.control) && flags.contains(.option)
                && !flags.contains(.command)
            if ctrlOpt && keycode == Engine.kcH { return "Ctrl+Opt+H opens Swap History" }
            if ctrlOpt && keycode == Engine.kcF { return "Ctrl+Opt+F switches baht mode" }
            return nil
        }

        /// settings.json form: {"keycode": 45, "mods": ["control", "option"]}.
        public var settingValue: [String: Any] {
            var mods: [String] = []
            if flags.contains(.control) { mods.append("control") }
            if flags.contains(.option) { mods.append("option") }
            if flags.contains(.shift) { mods.append("shift") }
            if flags.contains(.command) { mods.append("command") }
            return ["keycode": keycode, "mods": mods]
        }

        /// The saved hotkey, or nil when missing or not allowed (then the default is used).
        public static func from(setting: Any?) -> Hotkey? {
            guard let d = setting as? [String: Any], let kc = d["keycode"] as? Int,
                  let mods = d["mods"] as? [String] else { return nil }
            var flags: Flags = []
            for m in mods {
                switch m {
                case "control": flags.insert(.control)
                case "option": flags.insert(.option)
                case "shift": flags.insert(.shift)
                case "command": flags.insert(.command)
                default: return nil
                }
            }
            let key = Hotkey(keycode: kc, flags: flags)
            return key.problem == nil ? key : nil
        }

        /// Whether a key press is this hotkey (extra or missing modifiers: no).
        public func matches(keycode: Int, flags: Flags) -> Bool {
            keycode == self.keycode && flags.intersection(Self.modifiers) == self.flags
        }
    }
}
