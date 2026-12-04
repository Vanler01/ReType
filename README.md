# Retype

A macOS menu-bar app that fixes text typed on the wrong keyboard layout — Thai ↔ English,
plus French, German, Italian and other Latin layouts — and reads numbers out in words
(Ctrl+Opt+N, configurable). Nothing you type is logged or sent anywhere.

- `swift/` — the current app (Swift, macOS 12+). Build: `bash swift/build_app.sh`.
  Tests: `bash swift/test.sh`.
- Python files at the top level — the original daemon the Swift app was ported from.
- `windows/` — an early C# port. Its English word list is not in the public repository;
  generate it on a Mac with `python3 tools/export_golden.py`.

See `CHANGELOG.md` for what changed in each version.

## Licence

**Source-available, not open source.** You may read the code. Copying, modifying,
redistributing or using it in other products needs written permission — see `LICENSE`.
Third-party components keep their own licences (`THIRD_PARTY_LICENSES.md`).
