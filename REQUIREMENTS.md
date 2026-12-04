# Retype — Requirements & How It Works

## ภาพรวม (Overview)

**Retype** คือ background daemon ที่คอยดักฟัง keystroke ทั่วทั้งระบบ
รองรับทั้งสองทิศทาง:

- **Direction A** — พิมพ์ภาษาไทยโดยไม่ตั้งใจ (keyboard อยู่โหมด Thai) แล้วกด Space → แนะนำคำภาษาอังกฤษ
  เช่น `ดนสกำพ` → suggest **folder**
- **Direction B** — พิมพ์ภาษาอังกฤษโดยไม่ตั้งใจ (keyboard อยู่โหมด EN) แล้วกด Space → แนะนำคำภาษาไทย
  เช่น `df` → suggest **กด**

กด Space อีกครั้งเพื่อยืนยัน (replace คำที่พิมพ์ด้วย suggestion), Esc/Backspace เพื่อยกเลิก

---

## Compatibility

| Hardware | รองรับ |
|---|---|
| Apple Silicon M1 / M1 Pro / M1 Max / M1 Ultra | ✅ |
| Apple Silicon M2 / M2 Pro / M2 Max / M2 Ultra | ✅ |
| Apple Silicon M3 / M3 Pro / M3 Max / M3 Ultra | ✅ |
| Apple Silicon M4 / M4 Pro / M4 Max / M4 Ultra | ✅ |
| Apple Silicon รุ่นใหม่ (M5+ / A18-based Mac chips) | ✅ รองรับ — โค้ดเป็น pure Python + native macOS API ไม่ผูกกับ chip generation |
| Intel Mac (2019+) ที่รัน macOS 12+ | ✅ ใช้ได้ แต่ไม่ใช่ target หลัก |

> **หมายเหตุ A18 / Neo-series chips:**  
> ทุก Mac chip รุ่นใหม่ที่รัน macOS 12 Monterey ขึ้นไปและมี `arm64` architecture
> จะรันโปรแกรมนี้ได้โดยไม่ต้องเปลี่ยนโค้ด เพราะ Python + PyObjC compile เป็น
> universal wheel ที่รองรับ arm64 โดยตรง

| macOS Version | รองรับ |
|---|---|
| macOS 12 Monterey | ✅ ขั้นต่ำที่รองรับ |
| macOS 13 Ventura | ✅ |
| macOS 14 Sonoma | ✅ |
| macOS 15 Sequoia | ✅ |
| macOS 26+ (Tahoe / ใหม่กว่า) | ✅ ทดสอบแล้ว (build 25F71) |

---

## System Requirements

### 1. Python
- **เวอร์ชั่นที่ต้องการ:** Python **3.10 ขึ้นไป** (แนะนำ 3.12+)
- **ที่มา:** ติดตั้งผ่าน [Homebrew](https://brew.sh) — `brew install python@3.13`  
  หรือดาวน์โหลดจาก [python.org](https://www.python.org)
- **ตรวจสอบ:** `python3 --version`

> Python ที่มากับ macOS (`/usr/bin/python3`) เป็นแค่ stub ที่ทริกให้ติดตั้ง Xcode CLT  
> **ไม่ควรใช้** — ให้ใช้ Homebrew Python แทน

### 2. Python Packages (pip)

| Package | Version | ทำอะไร |
|---|---|---|
| `pyobjc-core` | ≥ 10.0 | Python bridge ไปหา Objective-C / macOS frameworks |
| `pyobjc-framework-Quartz` | ≥ 10.0 | `CGEventTap` — ดักจับ keyboard event ทั้งระบบ |
| `pyobjc-framework-Cocoa` | ≥ 10.0 | `AppKit.NSPanel`, `NSTextField` — สร้าง floating overlay window |
| `pythainlp` | ≥ 5.0 | คลังคำศัพท์ภาษาไทย 62,101 คำ (แนะนำอย่างยิ่ง) |

**ติดตั้งทั้งหมดครั้งเดียว:**
```bash
pip3 install pyobjc pythainlp --break-system-packages
```
(flag `--break-system-packages` จำเป็นถ้าใช้ Homebrew Python ที่ macOS lock ไว้)

> **PyThaiNLP** เป็น optional แต่แนะนำอย่างยิ่ง — ถ้าไม่ติดตั้ง โปรแกรมจะ fallback
> ไปใช้ structural check (พยัญชนะ/สระ) ซึ่งแม่นยำน้อยกว่า

### 3. System Dictionary (built-in)
- `/usr/share/dict/words` — ไฟล์นี้มีมาใน macOS ทุกรุ่น (~235,000 คำ)
- ใช้เพื่อ validate ว่า string ที่แปลงแล้วเป็นคำ English จริง (Direction A)
- **ไม่ต้องติดตั้งอะไรเพิ่ม**

### 4. Keyboard Layout
- โปรแกรมนี้ออกแบบสำหรับ **Thai Kedmanee** layout (ค่าเริ่มต้นของ macOS)
- ถ้าใช้ Thai Pattachote → แก้ไข mapping ใน `keyboard_map.py`

---

## สิทธิ์การเข้าถึงที่ขอ (Permissions Required)

### 🔐 Accessibility (สำคัญมาก — ต้องทำก่อน)

**ทำไมถึงต้องการ:**  
`CGEventTapCreate` เป็น macOS API สำหรับดักจับ global keyboard event ก่อนที่จะถึงแอปพลิเคชันอื่น
macOS กำหนดให้แอปที่ต้องการทำสิ่งนี้ต้องได้รับ Accessibility permission ก่อน
มิฉะนั้น `CGEventTapCreate` จะ return `nil` และ daemon จะหยุดทำงานทันที

**สิ่งที่โปรแกรมเข้าถึงจริง:**
- ✅ อ่าน keystroke ที่พิมพ์ (เพื่อตรวจว่าเป็นภาษาไทยหรือไม่)
- ✅ ส่ง keyboard event แทน (backspace + พิมพ์คำใหม่ เมื่อผู้ใช้ยืนยัน)
- ✅ เชื่อมต่อ internet ครั้งเดียวตอน startup เพื่อ update คลังคำศัพท์ (ไม่เกินวันละ 1 ครั้ง)
- ❌ ไม่ log หรือ save keystroke ใดๆ
- ❌ ไม่ส่งข้อมูลการพิมพ์ออก network
- ❌ ไม่อ่าน clipboard หรือ screen content

**วิธีให้สิทธิ์:**
```
System Settings
  → Privacy & Security
    → Accessibility
      → กดปุ่ม "+" แล้วเพิ่ม:
          /opt/homebrew/bin/python3
        หรือ
          /Applications/Terminal.app
```

> ถ้าใช้ iTerm2, VS Code Terminal, หรือ terminal อื่น → ให้เพิ่ม app นั้นแทน

---

## วิธีการทำงาน (How It Works)

### Architecture

```
Keyboard Input
     │
     ▼
[CGEventTap — kCGHeadInsertEventTap]
     │   ดักจับ kCGEventKeyDown ทุกตัว ก่อนถึงแอปพลิเคชัน
     │
     ▼
[Word Buffer + Mode Detection]
     │   "thai" mode: เก็บ Thai Unicode chars (U+0E00–U+0E7F)
     │   "en" mode: เก็บ Kedmanee-mappable ASCII chars
     │   รีเซ็ตเมื่อเจอตัวอักษรอื่น, Enter, Tab, หรือ mode switch
     │
     ▼ (เมื่อกด Space)
[_get_suggestion()]
     │
     │  Direction A (thai mode):
     │    ① ทุก char อยู่ใน Kedmanee map?
     │    ② คำนั้นเป็นคำไทยจริงๆ ไหม? (ถ้าใช่ → ไม่ suggest)
     │    ③ อยู่ใน personal exclusion list ไหม?
     │    ④ ผลลัพธ์ English เป็นคำจริงใน /usr/share/dict/words?
     │
     │  Direction B (en mode):
     │    ① ทุก char อยู่ใน Kedmanee map?
     │    ② คำนั้นเป็นคำ English จริงๆ ไหม? (dict + internet slang → ไม่ suggest)
     │    ③ อยู่ใน personal exclusion list ไหม?
     │    ④ ผลลัพธ์ Thai เป็นคำไทยจริงใน PyThaiNLP corpus?
     │
     ▼ (ถ้ามี suggestion)
[NSPanel Overlay]
     │   แสดงกรอบลอย: "⌨  folder   Space=accept  Esc=dismiss"
     │   ไม่ขโมย focus จาก app ที่กำลังใช้งานอยู่
     │   แสดงบน screen ที่ mouse cursor อยู่
     │   แสดงบนทุก Desktop / Space
     │
     ├── Space → Accept: BS×n + พิมพ์คำ + Space
     │                   บันทึก accept → รีเซ็ต exclusion counter
     │
     └── Esc/BS → Dismiss: บันทึก dismiss count
                            ครบ 2 ครั้ง → เพิ่มเข้า personal exclusion list
                            (คำนั้นจะไม่ถูก suggest อีกต่อไป)
```

### Personal Exclusion Learning

โปรแกรมจะเรียนรู้พฤติกรรมของผู้ใช้แต่ละคน:
- **Dismiss 2 ครั้ง** → คำนั้นเข้า personal exclusion list — ไม่ suggest อีก
- **Accept** → รีเซ็ต counter และลบออกจาก exclusion list (กรณีเพิ่มผิด)
- บันทึกใน `cache/user_learned.json` — คงอยู่ข้ามการ restart

### Automatic Corpus Update

ทุกครั้งที่เปิดโปรแกรม daemon thread จะ:
1. เช็คว่า update ครั้งล่าสุดนานกว่า 24 ชั่วโมงหรือไม่
2. ถ้าใช่ → ดึงคลังคำศัพท์ใหม่จาก:
   - **PyThaiNLP** — คลังคำไทยอย่างเป็นทางการ (62,101+ คำ)
   - **Wiktionary API** — EN internet slang 3 หมวด: `English_internet_slang`, `English_text_messaging_abbreviations`, `English_internet_abbreviations`
3. บันทึก cache ใน `cache/` directory
4. ไม่ block การเริ่มต้นโปรแกรม (daemon thread แยกต่างหาก)

### Keyboard Layout Mapping (Kedmanee)

```
QWERTY:  q  w  e  r  t  y  u  i  o  p
Thai:    ๆ  ไ  ำ  พ  ะ  ั  ี  ร  น  ย

QWERTY:  a  s  d  f  g  h  j  k  l  ;
Thai:    ฟ  ห  ก  ด  เ  ้  ่  า  ส  ว

QWERTY:  z  x  c  v  b  n  m  ,  .  /
Thai:    ผ  ป  แ  อ  ิ  ื  ท  ม  ใ  ฝ
```

---

## Resource Usage (ทรัพยากรที่ใช้)

| Resource | ปริมาณ |
|---|---|
| RAM | ~35–50 MB (Python + NSApplication + PyThaiNLP corpus) |
| CPU | ~0% เมื่อ idle, spike เล็กน้อย <1ms ต่อ keystroke |
| Disk | ~2 MB (source files) + PyObjC + PyThaiNLP packages + `cache/` (~50 KB) |
| Network | ต่ำมาก — เชื่อมต่อครั้งเดียวต่อวัน ดึง corpus update (< 500 KB) |
| Battery impact | ต่ำมาก — event-driven, ไม่มี polling loop |

---

## ติดตั้งและรัน

### ครั้งแรก

```bash
# 1. ให้สิทธิ์ Accessibility ก่อน (ดูด้านบน)

# 2. ติดตั้ง Python packages
pip3 install pyobjc pythainlp --break-system-packages

# 3. ติดตั้งเป็น LaunchAgent (auto-start ตอน login)
bash ~/build-features/retype/install.sh
```

### รันชั่วคราว (ไม่ auto-start)

```bash
python3 ~/build-features/retype/main.py
```

### หยุด / ถอนการติดตั้ง

```bash
bash ~/build-features/retype/uninstall.sh
```

### ดู Log

```bash
tail -f ~/Library/Logs/retype.log
tail -f ~/Library/Logs/retype.launchd.log
```

### ดู Personal Exclusion List

```bash
cat ~/build-features/retype/cache/user_learned.json
```

---

## Troubleshooting

| ปัญหา | สาเหตุ | วิธีแก้ |
|---|---|---|
| `ERROR: Cannot create keyboard event tap` | ไม่มี Accessibility permission | System Settings → Privacy & Security → Accessibility → เพิ่ม Python/Terminal |
| Popup ไม่ขึ้น ทั้งที่พิมพ์ถูก | คำที่แปลงได้ไม่อยู่ใน dictionary หรืออยู่ใน exclusion list | ดู `cache/user_learned.json` ว่าคำนั้นถูก exclude ไปหรือเปล่า |
| Popup ขึ้นมาแต่ไม่ replace | ลอง revoke + grant Accessibility ใหม่ | บางครั้ง permission cache ต้องรีเฟรช |
| คำที่ถูก exclude ไปแล้วอยากให้ suggest ใหม่ | อยู่ใน personal exclusion list | แก้ไข `cache/user_learned.json` ลบชื่อคำออกจาก `en_exclusions` หรือ `th_exclusions` |
| ใช้กับ Thai Pattachote layout | mapping ผิด | แก้ไข `EN_TO_THAI` ใน `keyboard_map.py` ให้ตรงกับ layout ของคุณ |

---

## Files ในโปรเจกต์นี้

```
retype/
├── main.py          — daemon หลัก: CGEventTap + state machine + suggestion logic
├── keyboard_map.py  — ตาราง Kedmanee Thai↔QWERTY และ conversion / validation logic
├── overlay.py       — NSPanel floating suggestion window
├── updater.py       — background corpus updater + UserTracker (personal exclusion)
├── cache/
│   ├── meta.json         — timestamp ของ update ล่าสุด
│   ├── en_internet.txt   — EN internet slang cache จาก Wiktionary (อัพเดทอัตโนมัติ)
│   └── user_learned.json — personal exclusion list + dismiss counters
├── install.sh       — ติดตั้งเป็น LaunchAgent
├── uninstall.sh     — ลบ LaunchAgent
├── REQUIREMENTS.md  — เอกสารนี้
└── REQUIREMENTS.txt — เอกสารเดียวกัน plain text format
```
