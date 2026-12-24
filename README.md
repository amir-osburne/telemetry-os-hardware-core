# TELEMETRY_OS // HARDWARE CORE

### Your PC's vital signs — in a sci-fi command HUD.

**A razor-sharp Windows desktop widget that turns cold hardware numbers into a living, glowing cockpit.** CPU load, GPU thermals, memory pressure and disk activity — all visible at a glance, all real, with a footprint small enough to forget it's running.

Built by **Amir Zarrabi** · [@amir-osburne](https://github.com/amir-osburne)

[![Download latest release](https://img.shields.io/badge/⬇_Download-Latest_Release-7C5CFF?style=for-the-badge)](../../releases/latest)
![Platform](https://img.shields.io/badge/platform-Windows%2010%20%7C%2011-0078D6?logo=windows&logoColor=white)
![Runtime](https://img.shields.io/badge/runtime-zero_dependencies-00C896)
![License](https://img.shields.io/badge/license-MIT-green)

<p align="center">
  <img src="assets/screenshot.png" alt="TELEMETRY_OS // HARDWARE CORE v9.2" width="356">
</p>

---

## Why you'll actually keep it on your desktop

- **It looks like nothing else.** Tactical-glass cards, neon ring gauges, orbiting GPU core, CRT strip charts and additive glow — rendered at 30 fps. Not another grey Task Manager clone.
- **It tells the truth.** Real CPU package temperature, real GPU temperature, fan speed and package power through LibreHardwareMonitor + PawnIO — not made-up numbers.
- **Your webcam and mic can't lie to you either.** The `CAM` and `MIC` pills glow amber when an app is *actually* using them, not when it merely has permission.
- **It doesn't eat the CPU it's supposed to be watching.** An incremental tile renderer redraws **only** the parts that changed — cutting CPU use to less than half of the first build (see [Performance](#performance)).
- **Zero install, zero dependencies.** One portable `SystemMonitor.exe`. No Python, no runtime, no background services. Double-click and it lives on your desktop.
- **It stays out of your way.** Sits *behind* your normal windows, saves its position, shows top processes only when you hover, and exposes a single right-click menu.

## The feature tour

### 1. CPU card — the pulse
- Giant live utilisation readout + glowing ring gauge with an animated sweep.
- Per-core activity strip so you can spot a single pegged core instantly.
- Live strip chart of CPU load history.
- Micro-metrics row: **package temperature · load · package power · clock speed**.
- Hover for the top processes currently eating CPU.

### 2. GPU card — the engine room
- GPU utilisation ring with an animated **orbiting-core gauge**.
- Dual-wave scrolling graph — a signature piece of the HUD.
- **Real GPU temperature and fan speed**, VRAM usage, board power and core clock.
- Hover for the top processes by GPU memory / engine usage.

### 3. Memory card — the cache
- Used-RAM percentage and a dual-layer ring: RAM pressure + standby cache.
- Memory graph with separate used and cache bands.
- Micro-metrics: **cache size · free RAM · memory power · bus clock**, along with RAM type and speed (`DDR4 / DDR5 / LPDDR5 …`).
- Hover for the single biggest RAM consumer.

### 4. Storage card — the I/O deck
- Disk activity percentage, read/write graph and an independent activity readout inside the ring.
- Micro-metrics: **IOPS · drive health · active time · power draw**.
- Disk model and capacity from WMI.
- Hover for top disk-I/O processes.

### 5. Header, footer & HUD extras
- **System state chip** — `NOMINAL` / `ELEVATED` / `CRITICAL`, reacting to load and temperature.
- Live CPU temperature badge, total package power, and a miniature **oscilloscope** tracing CPU rhythm.
- **Network speed** (up/down) in the footer.
- Hottest core temperature + top RAM process on the right — a quick "what's hot, what's hungry" answer.
- **Alert borders** pulse around a card when its load or temperature crosses warning levels.
- **Interactions**
  - Drag anywhere to move — position is saved for next time.
  - Hover a card → top-process tooltip.
  - Hover the top-right corner → close button.
  - Right-click → **Always on top** / **Exit**.
  - Single-instance guard so you never end up with duplicates.
  - Runs behind normal windows by default, just like a proper desktop widget.

## Honest privacy indicators

| Pill | What it detects | How |
| --- | --- | --- |
| **MIC** | Any application actively capturing from a microphone | Windows Core Audio / WASAPI capture-session enumeration |
| **CAM** | Any application with an active webcam capture | Windows ConsentStore camera access registry |

Amber = active, grey = idle. Works with browsers, recorders, meeting apps — anything that goes through Windows.

## Real sensors, with a graceful fallback

On first launch Windows shows a **UAC** prompt for the tiny bundled helper (`SystemMonitorSensors.exe`, built on **LibreHardwareMonitorLib 0.9.6 + PawnIO**). Approve it once and you get real CPU/GPU temperatures, GPU fan, package power and clocks. The helper runs only while the widget is open and shuts down with it.

Decline UAC? The widget still runs and still shows real data:

- GPU temperature remains real on AMD cards through ATI ADL (no elevation required).
- CPU temperature, fan, power and clocks fall back to smooth, load-based estimates.

Load, memory, VRAM, disk, network and GPU-engine usage are *always* real, with no elevation needed.

## Performance

| Build | CPU usage (one logical core) | What changed |
| --- | --- | --- |
| v9.2 initial | 46–49 % | Full-widget 356×812 repaint + full-image upload every frame |
| v9.2 final | **~17–20 % avg** (up to ~27 % under heavy system load) | Per-tile incremental rendering, state-keyed redraws, synchronized decorative animation |

How the tile renderer works:

- The widget is divided into ~29 small, non-overlapping `PhotoImage` tiles — every gauge, big percentage, graph, core strip and alert border gets its own image.
- Each tile owns a **quantized state key**. If the key hasn't changed, the tile is skipped completely: no drawing, no downsampling, no composition, no upload.
- In steady state only the oscilloscope, the GPU orbit ring, the GPU graph and genuinely changing readouts do any work.
- Purely decorative animations are synchronized at a low update rate, so frames with no visible change stay truly idle.

## Tech stack

| Layer | Technology |
| --- | --- |
| Language | Python 3 |
| UI | `tkinter` canvas, per-tile `PhotoImage` layers |
| 2× light rendering | Pillow — additive `ImageChops` light layers, `reduce(2)` downsample |
| Metrics | `psutil`, Windows PDH counters (`ctypes`), WMI, ATI ADL |
| Privacy | Core Audio COM / WASAPI, ConsentStore registry |
| Sensor helper | C# (.NET Framework) + LibreHardwareMonitorLib + PawnIO |
| Packaging | PyInstaller single-file windowed executable |

## Download & run

1. Grab **`SystemMonitor.exe`** from the [latest release](../../releases/latest) (or `SystemMonitor-Windows.zip` for the exe + Persian guide).
2. Double-click it. Approve the one-time UAC prompt for real hardware sensors (or decline — it still works).
3. Optional: put a shortcut in `shell:startup` to launch with Windows.

> Windows 10/11 x64 · ~38.7 MB portable exe · no installer · runs only while open.

## Build from source

```bat
python -m pip install pillow psutil pyinstaller
build.bat
```

`build.bat` runs PyInstaller (`--onefile --windowed`) and bundles `sensors/` into `release\SystemMonitor.exe`.

The elevated helper is a single C# file (`sensors\SensorBridge.cs`):

```bat
csc.exe /nologo /target:winexe /optimize+ /r:LibreHardwareMonitorLib.dll /out:SystemMonitorSensors.exe SensorBridge.cs
```

## Project structure

```text
telemetry-os-hardware-core/
├─ monitor.py                   # full widget source (~3,300 lines)
├─ sensors/
│  ├─ SensorBridge.cs           # elevated sensor helper (LibreHardwareMonitor + PawnIO)
│  ├─ SystemMonitorSensors.exe  # compiled helper
│  ├─ build_helper.bat
│  └─ *.dll                     # helper dependencies
├─ assets/screenshot.png
├─ build.bat                    # PyInstaller build script
├─ icon.ico
├─ LICENSE
└─ README.md
```

## Good to know

- Windows 10/11 x64 only — PDH, Core Audio, ConsentStore and ADL are Windows APIs by design.
- Camera state follows the Windows ConsentStore, so it can trail real activity by a second or two.
- The helper needs elevation only because modern CPU/GPU sensor access uses a signed kernel driver. It is started on demand and exits with the widget.
- Bundled third-party components in `sensors/`: **LibreHardwareMonitorLib 0.9.6** (MPL-2.0) and **PawnIO**.

---

## فارسی

### ضربان رایانه‌تان، روی یک هد‌آپ سایبری

**TELEMETRY_OS // HARDWARE CORE** یک ویجت دسکتاپ ویندوز است که اعداد خام سخت‌افزار را به یک کابین خلبان زنده و درخشان تبدیل می‌کند: مصرف CPU، دمای GPU، فشار حافظه و فعالیت دیسک، همه در یک نگاه — همه واقعی — با مصرفی که تقریباً فراموشش می‌کنید.

**چرا دوستش دارید؟**

- **ظاهری که شبیه هیچ چیز دیگری نیست:** کارت‌های شیشه‌ای تاکتیکی، گیج‌های حلقه‌ای نئونی، هستهٔ مداری GPU، نمودارهای CRT و درخشش لایه‌ای.
- **داده‌های واقعی، نه نمایشی:** دمای واقعی CPU و GPU، سرعت فن و توان مصرفی با LibreHardwareMonitor + PawnIO.
- **نشانگرهای صادق دوربین و میکروفون:** قرص‌های `CAM` و `MIC` فقط وقتی که برنامه‌ای *واقعاً* در حال استفاده است کهربایی می‌شوند.
- **سبک روی CPU:** رندر کاشی‌ای افزایشی فقط بخش‌های تغییرکرده را می‌کشد؛ مصرف CPU از ~۵۰٪ یک هسته به میانگین ~۱۷–۲۰٪ یک هسته رسیده است.
- **بدون نصب و بدون وابستگی:** فقط یک فایل `SystemMonitor.exe`؛ نه پایتون لازم است، نه نصب‌کننده.
- **سر راه شما نیست:** پشت پنجره‌های معمولی می‌ماند، جای خود را به خاطر می‌سپارد و جز با هاور یا راست‌کلیک مزاحم نمی‌شود.

**امکانات کلیدی**

- **کارت CPU:** درصد مصرف زنده، گیج حلقه‌ای، نوار فعالیت هر هسته، نمودار تاریخچه، دما/بار/توان/فرکانس و تولتیپ پروسه‌های پرمصرف.
- **کارت GPU:** مصرف GPU، حلقهٔ مداری متحرک، نمودار موج دوتایی، دمای واقعی، فن، VRAM، توان و فرکانس.
- **کارت رم:** درصد مصرف و حلقهٔ دولایه (مصرف + کش)، نمودار مصرف/کش، نوع و سرعت رم، کش/آزاد/توان/باس و پرمصرف‌ترین پروسه.
- **کارت دیسک:** درصد فعالیت، نمودار خواندن/نوشتن، IOPS، سلامت، توان، مدل و ظرفیت دیسک.
- **هدر و فوتر:** وضعیت سیستم (`NOMINAL / ELEVATED / CRITICAL`)، دمای CPU، توان کل، اسیلوسکوپ زنده، سرعت شبکه، داغ‌ترین هسته و پرمصرف‌ترین پروسهٔ رم.
- **تعامل‌ها:** جابه‌جایی با درگ و ذخیرهٔ موقعیت، تولتیپ پروسه‌ها، دکمهٔ بستن در گوشه، منوی راست‌کلیک (همیشه بالا / خروج) و تک‌نمونه‌ای.
- **حسگر واقعی با افت امن:** با تأیید UAC یک بار، حسگر ارتقایافته فعال می‌شود؛ با رد کردن آن هم دمای GPU روی کارت‌های AMD واقعی می‌ماند و بقیه با تخمین نرم محاسبه می‌شود.

**دریافت:** از بخش [Releases](../../releases/latest) فایل `SystemMonitor.exe` (یا `SystemMonitor-Windows.zip`) را دانلود کنید — ویندوز ۱۰/۱۱ ۶۴ بیتی، حدود ۳۸٫۷ مگابایت، قابل حمل.

---

**Designed & developed by Amir Zarrabi** — [github.com/amir-osburne](https://github.com/amir-osburne)

Licensed under the [MIT License](LICENSE).
