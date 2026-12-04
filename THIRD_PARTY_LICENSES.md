# Third-party licences — Retype

Retype (formerly en-th-word-swap) is licensed under CC BY-NC-ND 4.0 (this public copy); see `LICENSE`. It uses
or incorporates the third-party components below, each under its own licence. The
list covers the Python daemon, the Swift macOS app (`swift/`) and the C# Windows
port (`windows/`). How each fact was determined is stated per component.

| Component | Licence | Where it is used |
|---|---|---|
| PyThaiNLP 5.3.4 (library) | Apache-2.0 | Python daemon imports it; newmm tokenizer ported to Swift and C#; bundled in the py2app build |
| PyThaiNLP corpora `words_th.txt`, `tnc_freq.txt` | CC0-1.0 | Python daemon; copied into `swift/Sources/RetypeCore/Resources/` (`thai_words.txt`, `tnc_freq.tsv`) and the Windows resources |
| PyObjC 12.1 | MIT | Python daemon (macOS APIs) |
| English word list (`/usr/share/dict/words`, macOS) | see note below | read at runtime by the Python daemon; a copy is committed as `windows/Retype.Core/Resources/english_words.txt` |
| Wiktionary category data | CC BY-SA 4.0 | fetched at runtime by `updater.py` into the local `cache/` only; not distributed |
| Python runtime, py2app / setuptools | PSF-2.0 / MIT | only inside a locally built `Retype.app` (`build_app.sh`) |
| xunit 2.9.0, xunit.runner.visualstudio 2.8.2, Microsoft.NET.Test.Sdk 17.10.0 | Apache-2.0 / MIT / MIT | C# test project only (`windows/Retype.Core.Tests`); never shipped |

The Swift port (`swift/Package.swift`) declares no external package dependencies:
it uses only Apple system frameworks (Foundation, AppKit, Quartz, NSSpellChecker).
The C# projects reference no NuGet packages apart from the test packages above.

---

## PyThaiNLP

- Licence: Apache License 2.0 (package metadata `License-Expression: Apache-2.0`; SPDX headers in the source files)
- Version checked: 5.3.4 (`pip3 show -v pythainlp`)
- Upstream: https://github.com/PyThaiNLP/pythainlp , https://pythainlp.org/
- Copyright: 2016-2026 PyThaiNLP Project (SPDX-FileCopyrightText in `pythainlp/tokenize/newmm.py` and `tcc_p.py`)
- NOTICE file: the 5.3.4 distribution contains no NOTICE file (only `LICENSE`), so there is no NOTICE text to reproduce.

This project ports PyThaiNLP code and therefore carries PyThaiNLP's attribution:

- `swift/Sources/RetypeCore/Newmm.swift` and `windows/Retype.Core/Newmm.cs` are
  derivative works (translations to Swift and C#) of `pythainlp/tokenize/newmm.py`
  and `pythainlp/tokenize/tcc_p.py` (PyThaiNLP 5.3.4, Apache-2.0,
  Copyright 2016-2026 PyThaiNLP Project). The upstream newmm code is itself based on
  notebooks by Korakot Chaovavanich; the TCC rules follow Theeramunkong et al. (2000).
  These files are marked as ported in their header comments; they were modified
  (translated and reduced to the all-Thai path that Retype needs). Each of those
  files states the PyThaiNLP origin in a header comment, as the licence's
  attribution and change-notice conditions require.
- The Python daemon calls `pythainlp.corpus` (`thai_words`, `tnc`) and
  `pythainlp.tokenize.word_tokenize` at runtime; the library is installed
  separately with `pip3 install pythainlp`, or bundled in a local py2app build.
- Apache-2.0 patent grant, warranty disclaimer and limitation of liability apply
  as set out in the licence text below.

Full licence text (verbatim, from `pythainlp-5.3.4.dist-info/licenses/LICENSE`):

```text
                                 Apache License
                           Version 2.0, January 2004
                        http://www.apache.org/licenses/

   TERMS AND CONDITIONS FOR USE, REPRODUCTION, AND DISTRIBUTION

   1. Definitions.

      "License" shall mean the terms and conditions for use, reproduction,
      and distribution as defined by Sections 1 through 9 of this document.

      "Licensor" shall mean the copyright owner or entity authorized by
      the copyright owner that is granting the License.

      "Legal Entity" shall mean the union of the acting entity and all
      other entities that control, are controlled by, or are under common
      control with that entity. For the purposes of this definition,
      "control" means (i) the power, direct or indirect, to cause the
      direction or management of such entity, whether by contract or
      otherwise, or (ii) ownership of fifty percent (50%) or more of the
      outstanding shares, or (iii) beneficial ownership of such entity.

      "You" (or "Your") shall mean an individual or Legal Entity
      exercising permissions granted by this License.

      "Source" form shall mean the preferred form for making modifications,
      including but not limited to software source code, documentation
      source, and configuration files.

      "Object" form shall mean any form resulting from mechanical
      transformation or translation of a Source form, including but
      not limited to compiled object code, generated documentation,
      and conversions to other media types.

      "Work" shall mean the work of authorship, whether in Source or
      Object form, made available under the License, as indicated by a
      copyright notice that is included in or attached to the work
      (an example is provided in the Appendix below).

      "Derivative Works" shall mean any work, whether in Source or Object
      form, that is based on (or derived from) the Work and for which the
      editorial revisions, annotations, elaborations, or other modifications
      represent, as a whole, an original work of authorship. For the purposes
      of this License, Derivative Works shall not include works that remain
      separable from, or merely link (or bind by name) to the interfaces of,
      the Work and Derivative Works thereof.

      "Contribution" shall mean any work of authorship, including
      the original version of the Work and any modifications or additions
      to that Work or Derivative Works thereof, that is intentionally
      submitted to Licensor for inclusion in the Work by the copyright owner
      or by an individual or Legal Entity authorized to submit on behalf of
      the copyright owner. For the purposes of this definition, "submitted"
      means any form of electronic, verbal, or written communication sent
      to the Licensor or its representatives, including but not limited to
      communication on electronic mailing lists, source code control systems,
      and issue tracking systems that are managed by, or on behalf of, the
      Licensor for the purpose of discussing and improving the Work, but
      excluding communication that is conspicuously marked or otherwise
      designated in writing by the copyright owner as "Not a Contribution."

      "Contributor" shall mean Licensor and any individual or Legal Entity
      on behalf of whom a Contribution has been received by Licensor and
      subsequently incorporated within the Work.

   2. Grant of Copyright License. Subject to the terms and conditions of
      this License, each Contributor hereby grants to You a perpetual,
      worldwide, non-exclusive, no-charge, royalty-free, irrevocable
      copyright license to reproduce, prepare Derivative Works of,
      publicly display, publicly perform, sublicense, and distribute the
      Work and such Derivative Works in Source or Object form.

   3. Grant of Patent License. Subject to the terms and conditions of
      this License, each Contributor hereby grants to You a perpetual,
      worldwide, non-exclusive, no-charge, royalty-free, irrevocable
      (except as stated in this section) patent license to make, have made,
      use, offer to sell, sell, import, and otherwise transfer the Work,
      where such license applies only to those patent claims licensable
      by such Contributor that are necessarily infringed by their
      Contribution(s) alone or by combination of their Contribution(s)
      with the Work to which such Contribution(s) was submitted. If You
      institute patent litigation against any entity (including a
      cross-claim or counterclaim in a lawsuit) alleging that the Work
      or a Contribution incorporated within the Work constitutes direct
      or contributory patent infringement, then any patent licenses
      granted to You under this License for that Work shall terminate
      as of the date such litigation is filed.

   4. Redistribution. You may reproduce and distribute copies of the
      Work or Derivative Works thereof in any medium, with or without
      modifications, and in Source or Object form, provided that You
      meet the following conditions:

      (a) You must give any other recipients of the Work or
          Derivative Works a copy of this License; and

      (b) You must cause any modified files to carry prominent notices
          stating that You changed the files; and

      (c) You must retain, in the Source form of any Derivative Works
          that You distribute, all copyright, patent, trademark, and
          attribution notices from the Source form of the Work,
          excluding those notices that do not pertain to any part of
          the Derivative Works; and

      (d) If the Work includes a "NOTICE" text file as part of its
          distribution, then any Derivative Works that You distribute must
          include a readable copy of the attribution notices contained
          within such NOTICE file, excluding those notices that do not
          pertain to any part of the Derivative Works, in at least one
          of the following places: within a NOTICE text file distributed
          as part of the Derivative Works; within the Source form or
          documentation, if provided along with the Derivative Works; or,
          within a display generated by the Derivative Works, if and
          wherever such third-party notices normally appear. The contents
          of the NOTICE file are for informational purposes only and
          do not modify the License. You may add Your own attribution
          notices within Derivative Works that You distribute, alongside
          or as an addendum to the NOTICE text from the Work, provided
          that such additional attribution notices cannot be construed
          as modifying the License.

      You may add Your own copyright statement to Your modifications and
      may provide additional or different license terms and conditions
      for use, reproduction, or distribution of Your modifications, or
      for any such Derivative Works as a whole, provided Your use,
      reproduction, and distribution of the Work otherwise complies with
      the conditions stated in this License.

   5. Submission of Contributions. Unless You explicitly state otherwise,
      any Contribution intentionally submitted for inclusion in the Work
      by You to the Licensor shall be under the terms and conditions of
      this License, without any additional terms or conditions.
      Notwithstanding the above, nothing herein shall supersede or modify
      the terms of any separate license agreement you may have executed
      with Licensor regarding such Contributions.

   6. Trademarks. This License does not grant permission to use the trade
      names, trademarks, service marks, or product names of the Licensor,
      except as required for reasonable and customary use in describing the
      origin of the Work and reproducing the content of the NOTICE file.

   7. Disclaimer of Warranty. Unless required by applicable law or
      agreed to in writing, Licensor provides the Work (and each
      Contributor provides its Contributions) on an "AS IS" BASIS,
      WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or
      implied, including, without limitation, any warranties or conditions
      of TITLE, NON-INFRINGEMENT, MERCHANTABILITY, or FITNESS FOR A
      PARTICULAR PURPOSE. You are solely responsible for determining the
      appropriateness of using or redistributing the Work and assume any
      risks associated with Your exercise of permissions under this License.

   8. Limitation of Liability. In no event and under no legal theory,
      whether in tort (including negligence), contract, or otherwise,
      unless required by applicable law (such as deliberate and grossly
      negligent acts) or agreed to in writing, shall any Contributor be
      liable to You for damages, including any direct, indirect, special,
      incidental, or consequential damages of any character arising as a
      result of this License or out of the use or inability to use the
      Work (including but not limited to damages for loss of goodwill,
      work stoppage, computer failure or malfunction, or any and all
      other commercial damages or losses), even if such Contributor
      has been advised of the possibility of such damages.

   9. Accepting Warranty or Additional Liability. While redistributing
      the Work or Derivative Works thereof, You may choose to offer,
      and charge a fee for, acceptance of support, warranty, indemnity,
      or other liability obligations and/or rights consistent with this
      License. However, in accepting such obligations, You may act only
      on Your own behalf and on Your sole responsibility, not on behalf
      of any other Contributor, and only if You agree to indemnify,
      defend, and hold each Contributor harmless for any liability
      incurred by, or claims asserted against, such Contributor by reason
      of your accepting any such warranty or additional liability.

   END OF TERMS AND CONDITIONS

   APPENDIX: How to apply the Apache License to your work.

      To apply the Apache License to your work, attach the following
      boilerplate notice, with the fields enclosed by brackets "{}"
      replaced with your own identifying information. (Don't include
      the brackets!)  The text should be enclosed in the appropriate
      comment syntax for the file format. We also recommend that a
      file or class name and description of purpose be included on the
      same "printed page" as the copyright notice for easier
      identification within third-party archives.

   Copyright {yyyy} {name of copyright owner}

   Licensed under the Apache License, Version 2.0 (the "License");
   you may not use this file except in compliance with the License.
   You may obtain a copy of the License at

       http://www.apache.org/licenses/LICENSE-2.0

   Unless required by applicable law or agreed to in writing, software
   distributed under the License is distributed on an "AS IS" BASIS,
   WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
   See the License for the specific language governing permissions and
   limitations under the License.
```

---

## PyThaiNLP corpora: `words_th.txt` and `tnc_freq.txt`

- Licence: Creative Commons Zero 1.0 Universal (CC0-1.0, public-domain dedication)
- Source of this fact: `pythainlp/corpus/corpus_license.md` in PyThaiNLP 5.3.4, which lists
  `tnc_freq.txt` ("Words and their frequencies, from Thai National Corpus") and
  `words_th.txt` ("List of Thai words") as PyThaiNLP-created word lists released
  under CC0-1.0. Upstream: https://github.com/PyThaiNLP/pythainlp-corpus/
- In this repository: `swift/Sources/RetypeCore/Resources/thai_words.txt`
  (62,101 words) and `tnc_freq.tsv` are generated by `tools/export_golden.py` from
  these corpora exactly as `keyboard_map.py` loads them; the Windows port carries the
  same files under `windows/Retype.Core/Resources/`.
- CC0 requires no notice; attribution is given here as a courtesy.
  Legal code: https://creativecommons.org/publicdomain/zero/1.0/legalcode
- Not independently verified: the licence status of the underlying Thai National
  Corpus (Chulalongkorn University) beyond PyThaiNLP's CC0 statement.

---

## PyObjC (pyobjc-core and pyobjc-framework-* packages)

- Licence: MIT
- Version checked: 12.1 (`pip3 show pyobjc`, `License: MIT`; licence text from `pyobjc_framework_cocoa-12.1.dist-info/licenses/LICENSE.txt`)
- Upstream: https://github.com/ronaldoussoren/pyobjc
- Use: imported at runtime (AppKit, Foundation, Quartz, ApplicationServices, CoreFoundation, PyObjCTools, objc); installed separately with `pip3`, not copied into this repository.

```text
(This is the MIT license, note that libffi-src is a separate product with its own license)

Copyright 2002, 2003 - Bill Bumgarner, Ronald Oussoren, Steve Majewski, Lele Gaifax, et.al.
Copyright 2003-2025 - Ronald Oussoren

 Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation files (the "Software"), to deal in the Software without restriction, including without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is furnished to do so, subject to the following conditions:

 The above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software.

 THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.
```

---

## English word list (macOS `/usr/share/dict/words`)

- The Python daemon reads the system file at runtime (not distributed by this project).
  For the Windows port, `windows/Retype.Core/Resources/english_words.txt` (about 234,000
  lower-cased words) was exported from that file by `tools/export_golden.py`.
- On macOS the file is the FreeBSD-derived `web2` list (Webster's Second International
  Dictionary, 1934; `/usr/share/dict/README` says "The 1934 copyright has lapsed,
  according to the supplier").
- Status: UNVERIFIED. The licence of this word list could not be determined with
  certainty from the machine; the README's statement comes from the original supplier
  and is not a formal licence. Before publishing the repository or the Windows build,
  replace this file with a clearly licensed word list or confirm the terms.

---

## Wiktionary (runtime data only)

- `updater.py` fetches English internet-slang category listings from the Wiktionary API
  (https://en.wiktionary.org/) into the user's local `cache/` at most once per 24 hours.
  Wiktionary text is licensed CC BY-SA 4.0 (https://creativecommons.org/licenses/by-sa/4.0/).
  Nothing from it is committed to or distributed with this repository.

---

## Python runtime, py2app and setuptools (local app build only)

- `build_app.sh` / `setup_app.py` build `Retype.app` with py2app, which copies a Python
  interpreter (PSF License 2.0, https://docs.python.org/3/license.html), the standard
  library and the `pythainlp` package into the bundle. A bundle built this way
  redistributes those components and must carry their licences (Python's PSF licence,
  PyThaiNLP's Apache-2.0 text above). py2app and setuptools themselves are MIT-licensed
  build tools (not installed on this machine, so not checked; stated from upstream
  knowledge). The Swift app (`swift/dist/RetypeSwift.app`) contains none of these.

## C# test packages (not shipped)

- xunit 2.9.0 and xunit.runner.visualstudio 2.8.2, Microsoft.NET.Test.Sdk 17.10.0,
  referenced in `windows/Retype.Core.Tests/Retype.Core.Tests.csproj`. Licences
  (Apache-2.0 for xunit, MIT for the other two) are stated from upstream knowledge,
  not verified here; they are test-time dependencies only.

## Icon

- The app icon is generated at build time by `tools/make_icon.py` from the SF Symbol
  "keyboard" and is not committed (`assets/*.icns` is git-ignored). Use of SF Symbols
  is subject to Apple's SF Symbols licence; check it before distributing a build.
