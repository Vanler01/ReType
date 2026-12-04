import Foundation

// Python's string semantics, which every rule in the specification is written
// in. The trap: a Swift `Character` is a grapheme cluster, so "กั" is ONE
// Character but TWO Python characters — Thai vowel and tone marks combine
// with the consonant before them. Every length, index, slice and per-character
// loop in this module therefore works on Unicode scalars, as Python does.

public extension String {
    /// Each Unicode scalar as its own string — Python's `list(s)`.
    var pyChars: [String] { unicodeScalars.map { String($0) } }

    /// Python's `len(s)`.
    var pyCount: Int { unicodeScalars.count }

    /// Python's `s[from:]` (scalar offsets).
    func pySuffix(from index: Int) -> String {
        var view = String.UnicodeScalarView()
        view.append(contentsOf: unicodeScalars.dropFirst(index))
        return String(view)
    }

    /// Python's `s[..<to]` (scalar offsets).
    func pyPrefix(_ count: Int) -> String {
        var view = String.UnicodeScalarView()
        view.append(contentsOf: unicodeScalars.prefix(count))
        return String(view)
    }

    /// Python's `s[a:b]` (scalar offsets).
    func pySlice(_ start: Int, _ end: Int) -> String {
        let scalars = Array(unicodeScalars)
        var view = String.UnicodeScalarView()
        view.append(contentsOf: scalars[max(0, start)..<min(end, scalars.count)])
        return String(view)
    }

    /// Python's `s.lower()`.
    var pyLower: String { lowercased() }

    /// Python's `s.upper()`.
    var pyUpper: String { uppercased() }

    /// Python's `s.capitalize()`: first character title-cased, the rest lower.
    var pyCapitalize: String {
        guard let first = unicodeScalars.first else { return self }
        return first.properties.titlecaseMapping + pySuffix(from: 1).lowercased()
    }

    /// Python's `s.islower()`: at least one cased character, all of them lower.
    var pyIsLower: Bool {
        var cased = false
        for scalar in unicodeScalars where scalar.properties.isCased {
            if !scalar.properties.isLowercase { return false }
            cased = true
        }
        return cased
    }

    /// Python's `s.isupper()`.
    var pyIsUpper: Bool {
        var cased = false
        for scalar in unicodeScalars where scalar.properties.isCased {
            if !scalar.properties.isUppercase { return false }
            cased = true
        }
        return cased
    }

    /// Python's `s.isalpha()`: non-empty, every character a letter (category
    /// L*). Unlike Swift's `isLetter`/`isAlphabetic`, Thai vowel marks
    /// (category Mn) are not letters here.
    var pyIsAlpha: Bool {
        !unicodeScalars.isEmpty && unicodeScalars.allSatisfy(\.pyIsAlpha)
    }

    /// Python's `s.isascii()`.
    var pyIsASCII: Bool { unicodeScalars.allSatisfy(\.isASCII) }
}

public extension Unicode.Scalar {
    /// Python's `c.isalpha()` for one character.
    var pyIsAlpha: Bool {
        switch properties.generalCategory {
        case .uppercaseLetter, .lowercaseLetter, .titlecaseLetter,
             .modifierLetter, .otherLetter:
            return true
        default:
            return false
        }
    }

    /// mixed.is_thai / main._script_of: the Thai block, U+0E00–U+0E7F.
    var isThai: Bool { value >= 0x0E00 && value <= 0x0E7F }
}

/// A stable sort — Python's `sorted` keeps equal elements in order, Swift's
/// `sort` does not promise to.
func stableSorted<T>(_ items: [T], by less: (T, T) -> Bool) -> [T] {
    items.enumerated().sorted { a, b in
        if less(a.element, b.element) { return true }
        if less(b.element, a.element) { return false }
        return a.offset < b.offset
    }.map(\.element)
}
