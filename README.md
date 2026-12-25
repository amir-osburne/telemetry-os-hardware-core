# TELEMETRY_OS // HARDWARE CORE

### Your PC's vital signs — in a sci-fi command HUD.

**A razor-sharp Windows desktop widget that turns cold hardware numbers into a living, glowing cockpit.** CPU load, GPU thermals, memory pressure and disk activity — all visible at a glance, all real, with a footprint small enough to forget it's running.

Built by **Amir Zarrabi** · [@amir-osburne](https://github.com/amir-osburne)

[![Download latest release](https://img.shields.io/badge/⬇_Download-Latest_Release-7C5CFF?style=for-the-badge)](../../releases/latest)
![Platform](https://img.shields.io/badge/platform-Windows%2010%20%7C%2011-0078D6?logo=windows&logoColor=white)
![Runtime](https://img.shields.io/badge/runtime-zero_dependencies-00C896)
![Installer](https://img.shields.io/badge/install-one_wizard,_one_UAC-FF8A3D)
![License](https://img.shields.io/badge/license-MIT-green)

<p align="center">
  <img src="assets/screenshot.png" alt="TELEMETRY_OS // HARDWARE CORE v9.2" width="356">
</p>

---

## Why you'll actually keep it on your desktop

- **It looks like nothing else.** Tactical-glass cards, neon ring gauges, orbiting GPU core, CRT strip charts and additive glow — rendered at 30 fps. Not another grey Task Manager clone.
- **It tells the truth.** Real CPU package temperature, real GPU temperature, fan speed and package power through LibreHardwareMonitor + PawnIO — not made-up numbers.
- **One install, zero nagging.** A proper Windows installer sets up the widget, a background sensor service and the signed PawnIO driver in one wizard. After that, **Windows never asks for administrator permission (UAC) again** — not at launch, not at sign-in.
- **It's already running when you sit down.** The sensor service starts with Windows, and the widget starts automatically when you sign in (can be turned off in the wizard).
- **Your webcam and mic can't lie to you either.** The `CAM` and `MIC` pills glow amber when an app is *actually* using them, not when it merely has permission.
- **It doesn't eat the CPU it's supposed to be watching.** An incremental tile renderer redraws **only** the parts that changed — cutting CPU use to less than half of the first build (see [Performance](#performance)).
- **Zero dependencies.** No Python, no runtime to install. The widget ships as a normal installed application (no self-extracting onefile exe).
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

## How the sensor system works (and why there is no UAC after setup)

```
┌─────────────────────────────┐        named pipe lease        ┌──────────────────────────────────────┐
│  SystemMonitor.exe          │  ───────────────────────────▶  │  TelemetryOS Sensor Service          │
│  (normal user, no admin)    │  ◀───────────────────────────  │  LocalSystem · auto-start at boot    │
└──────────────┬──────────────┘                                └──────────────────┬───────────────────┘
               │ reads (read-only)                                                │ samples only while
               ▼                                                                  ▼ the widget is open
   C:\ProgramData\TelemetryOS\sensors.json  ◀──────────── atomic JSON ────  LibreHardwareMonitor + PawnIO
```

- **The installer** (`TelemetryOS-Setup-9.2.1.exe`) is the only step that asks for administrator permission. It installs the app under `Program Files\TelemetryOS`, registers the **TelemetryOS Sensor Service** as an auto-start `LocalSystem` service, and installs the **signed PawnIO driver** once (if it isn't already present).
- **The sensor service** (`SystemMonitorSensors.exe --service`) starts with Windows. It reads CPU/GPU temperatures, GPU fan, package power and clocks through LibreHardwareMonitor + PawnIO and writes a tiny atomic JSON snapshot to `%ProgramData%\TelemetryOS\sensors.json`.
- **It is idle when you are not looking.** The service only samples while the widget holds the named-pipe lease (`\\.\pipe\TelemetryOS.Sensors.v1`). Close the widget and the service stops polling hardware completely — it just waits for the next connection.
- **The widget** runs as a normal, non-elevated user process. It holds the pipe lease, reads the snapshot, and never launches elevated helpers or installers at runtime. No UAC prompts, ever.
- **Permissions are locked down.** `%ProgramData%\TelemetryOS` is owned by `SYSTEM` / `Administrators`; standard users have read-only access, which is all the widget needs.
- **No more WinRing0.** The old v9.2.0 helper bundled WinRing0, which Microsoft Defender rightly flags as a vulnerable driver (`VulnerableDriver:WinNT/Winring0`). v9.2.1 has **zero** WinRing0 components; only the signed PawnIO driver is used, and it is installed by the wizard, not by the app at runtime.

### What if the sensor service is unavailable?

The widget still runs and still shows real data:

- GPU temperature remains real on AMD cards through ATI ADL (no elevation required).
- CPU temperature, fan, power and clocks fall back to smooth, load-based estimates.
- Load, memory, VRAM, disk, network and GPU-engine usage are *always* real.

## Performance

| Build | CPU usage (one logical core) | What changed |
| --- | --- | --- |
| v9.2 initial | 46–49 % | Full-widget 356×812 repaint + full-image upload every frame |
| v9.2 final | **~17–20 % avg** when behind other windows (up to ~27 % under heavy system load) | Per-tile incremental rendering, state-keyed redraws, synchronized decorative animation |
| v9.2.1 | same renderer + **~0.7–1.5 %** for the always-on sensor service while the widget is open (~0.3 % idle) | Service-based sensors, onedir build, no onefile extraction |

Measurements are from the development machine (8 logical cores). A widget that is fully visible on the desktop does more compositing work than one tucked behind other windows.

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
| Sensor service | C# (.NET Framework 4.x, `ServiceBase`) + LibreHardwareMonitorLib 0.9.6 + PawnIO |
| Widget packaging | PyInstaller **onedir** (normal installed folder, no self-extraction) |
| Installer | Inno Setup 6 (wizard, service registration, startup entry, uninstaller) |

## Download & install

1. Download **`TelemetryOS-Setup-9.2.1.exe`** from the [latest release](../../releases/latest).
2. Run it and click through the wizard. It asks for administrator permission **once** (needed to register the sensor service and install PawnIO).
3. On the Tasks page, leave **“Start TelemetryOS automatically when I sign in to Windows”** checked if you want auto-start (default: on).
4. Finish. The widget launches immediately, and from then on it starts with Windows — no UAC prompts, no shortcuts to create.

What the installer does:

- Copies the widget to `C:\Program Files\TelemetryOS` and adds Start Menu / optional Desktop shortcuts.
- Installs the signed **PawnIO** driver if missing.
- Registers and starts the **TelemetryOS Sensor Service** (`TelemetryOSSensors`, auto-start, LocalSystem).
- Adds the per-user startup entry `HKCU\Software\Microsoft\Windows\CurrentVersion\Run\TelemetryOS`.
- Upgrades cleanly over v9.2.0: closes the old widget, removes the legacy per-user helper and its old files.

Uninstall via **Settings → Apps → TelemetryOS Hardware Core** (or the Start Menu shortcut). It stops and deletes the service, removes the startup entry, shortcuts, Program Files files and the `ProgramData\TelemetryOS` snapshot.

> **Windows 10/11 x64** · installer ~30 MB (30,251,709 bytes) · installed ~79 MB · no Python needed.
>
> **SHA-256** (`TelemetryOS-Setup-9.2.1.exe`): `1ce5c8ce039edbaf910ee420db002067a76d00134fb5bf2bcda59863d1c5cd36`
>
> **About the “Unknown publisher” warning:** the binaries are not code-signed (no certificate budget), so Windows SmartScreen may show a blue “Windows protected your PC” dialog the first time you run the installer. Click **More info → Run anyway**. The sensor service, installer and PawnIO installation are all covered by the checksums below. If you prefer to verify first, compare the SHA-256 of the downloaded file with the value in the release notes.

## Build from source

```bat
python -m pip install pillow psutil pyinstaller
build.bat
```

`build.bat` runs PyInstaller in **onedir** mode with the version resource (`version_info.txt`) and writes `build\dist\SystemMonitor\SystemMonitor.exe` plus `_internal\`.

Rebuild the sensor service/helper (requires .NET Framework 4.x):

```bat
cd sensors
build_helper.bat
:: equivalent to:
csc.exe /nologo /target:winexe /optimize+ /win32manifest:app.manifest /r:System.ServiceProcess.dll ^
  /r:LibreHardwareMonitorLib.dll /out:SystemMonitorSensors.exe SensorBridge.cs
```

Build the installer (requires [Inno Setup 6](https://jrsoftware.org/isinfo.php)):

```bat
build_installer.bat
```

It stages the widget + sensor runtime into `build\stage` and compiles `installer\TelemetryOS.iss` to `release\TelemetryOS-Setup-<version>.exe`.

## Project structure

```text
telemetry-os-hardware-core/
├─ monitor.py                   # full widget source (~3,300 lines)
├─ sensors/
│  ├─ SensorBridge.cs           # sensor Windows service + legacy dev helper
│  ├─ app.manifest              # asInvoker manifest, Win10/11 compatibility
│  ├─ SystemMonitorSensors.exe  # compiled service/helper
│  ├─ build_helper.bat
│  ├─ PawnIO_setup.exe          # signed driver installer (run once by setup)
│  └─ *.dll                     # LibreHardwareMonitor + dependencies
├─ installer/
│  ├─ TelemetryOS.iss           # Inno Setup wizard script
│  └─ BEFORE.txt                # bilingual “what gets installed” page
├─ assets/screenshot.png
├─ build.bat                    # PyInstaller onedir build script
├─ build_installer.bat          # stage + compile installer
├─ version_info.txt             # Windows version resource (author / product)
├─ icon.ico
├─ LICENSE
└─ README.md
```

## Good to know

- Windows 10/11 x64 only — PDH, Core Audio, ConsentStore, ADL and the service/pipe model are Windows APIs by design.
- Camera state follows the Windows ConsentStore, so it can trail real activity by a second or two.
- The sensor service runs as `LocalSystem` because reading CPU/GPU sensors requires the signed PawnIO kernel driver. It does not poll hardware while the widget is closed.
- The widget and installer are **not code-signed** (see the SmartScreen note above). Real CPU/GPU sensors still work; signing can be added later without changing the architecture.
- Bundled third-party components in `sensors/`: **LibreHardwareMonitorLib 0.9.6** (MPL-2.0) and **PawnIO**.
- Upgrading from v9.2.0 portable? Just run the new installer. Your saved widget position in `%APPDATA%\TelemetryOS\config.json` is kept.

---

## فارسی

### ضربان رایانه‌تان، روی یک هد‌آپ سایبری

**TELEMETRY_OS // HARDWARE CORE** یک ویجت دسکتاپ ویندوز است که اعداد خام سخت‌افزار را به یک کابین خلبان زنده و درخشان تبدیل می‌کند: مصرف CPU، دمای GPU، فشار حافظه و فعالیت دیسک، همه در یک نگاه — همه واقعی — با مصرفی که تقریباً فراموشش می‌کنید.

**چرا دوستش دارید؟**

- **ظاهری که شبیه هیچ چیز دیگری نیست:** کارت‌های شیشه‌ای تاکتیکی، گیج‌های حلقه‌ای نئونی، هستهٔ مداری GPU، نمودارهای CRT و درخشش لایه‌ای.
- **داده‌های واقعی، نه نمایشی:** دمای واقعی CPU و GPU، سرعت فن و توان مصرفی با LibreHardwareMonitor + PawnIO.
- **یک نصب، بدون مزاحمت:** نصب‌کنندهٔ ویزاردی برنامه، سرویس حسگر و درایور امضاشدهٔ PawnIO را یک‌جا نصب می‌کند. بعد از آن **دیگر ویندوز هیچ‌وقت اجازهٔ Administrator (UAC) نمی‌خواهد** — نه هنگام اجرا، نه هنگام روشن‌شدن سیستم.
- **خودش با ویندوز بالا می‌آید:** سرویس حسگر با بوت و ویجت با ورود به ویندوز اجرا می‌شود (قابل غیرفعال‌کردن در ویزارد).
- **نشانگرهای صادق دوربین و میکروفون:** قرص‌های `CAM` و `MIC` فقط وقتی که برنامه‌ای *واقعاً* در حال استفاده است کهربایی می‌شوند.
- **سبک روی CPU:** رندر کاشی‌ای افزایشی فقط بخش‌های تغییرکرده را می‌کشد؛ مصرف CPU از ~۵۰٪ یک هسته به میانگین ~۱۷–۲۰٪ یک هسته (پشت پنجره‌ها) رسیده است.
- **بدون وابستگی:** نه پایتون لازم است، نه Runtime؛ ویجت به‌صورت برنامهٔ نصب‌شده اجرا می‌شود، نه exe تک‌فایلی خودبازشونده.
- **سر راه شما نیست:** پشت پنجره‌های معمولی می‌ماند، جای خود را به خاطر می‌سپارد و جز با هاور یا راست‌کلیک مزاحم نمی‌شود.

**امکانات کلیدی**

- **کارت CPU:** درصد مصرف زنده، گیج حلقه‌ای، نوار فعالیت هر هسته، نمودار تاریخچه، دما/بار/توان/فرکانس و تولتیپ پروسه‌های پرمصرف.
- **کارت GPU:** مصرف GPU، حلقهٔ مداری متحرک، نمودار موج دوتایی، دمای واقعی، فن، VRAM، توان و فرکانس.
- **کارت رم:** درصد مصرف و حلقهٔ دولایه (مصرف + کش)، نمودار مصرف/کش، نوع و سرعت رم، کش/آزاد/توان/باس و پرمصرف‌ترین پروسه.
- **کارت دیسک:** درصد فعالیت، نمودار خواندن/نوشتن، IOPS، سلامت، توان، مدل و ظرفیت دیسک.
- **هدر و فوتر:** وضعیت سیستم (`NOMINAL / ELEVATED / CRITICAL`)، دمای CPU، توان کل، اسیلوسکوپ زنده، سرعت شبکه، داغ‌ترین هسته و پرمصرف‌ترین پروسهٔ رم.
- **تعامل‌ها:** جابه‌جایی با درگ و ذخیرهٔ موقعیت، تولتیپ پروسه‌ها، دکمهٔ بستن در گوشه، منوی راست‌کلیک (همیشه بالا / خروج) و تک‌نمونه‌ای.
- **حسگر واقعی بدون UAC تکراری:** سرویس حسگر با دسترسی SYSTEM فقط وقتی ویجت باز است نمونه‌برداری می‌کند و خروجی را در `C:\ProgramData\TelemetryOS\sensors.json` می‌نویسد؛ ویجت عادی (بدون دسترسی ادمین) آن را می‌خواند. اگر سرویس در دسترس نباشد، دمای GPU روی کارت‌های AMD واقعی می‌ماند و بقیه با تخمین نرم محاسبه می‌شود.

**نصب:** از بخش [Releases](../../releases/latest) فایل **`TelemetryOS-Setup-9.2.1.exe`** را دانلود کنید. ویزارد را جلو ببرید؛ فقط همین یک بار ویندوز اجازهٔ Administrator می‌خواهد (برای ثبت سرویس و نصب درایور PawnIO). تیک «اجرا با شروع ویندوز» به‌صورت پیش‌فرض روشن است. اگر SmartScreen پیام «Unknown publisher» داد: **More info → Run anyway**.

**حذف:** Settings → Apps → TelemetryOS Hardware Core (یا Shortcut حذف در Start Menu). سرویس، استارت‌آپ، فایل‌ها و دادهٔ ProgramData پاک می‌شوند.

**نکتهٔ امنیتی:** نسخهٔ قدیمی v9.2.0 درایور WinRing0 را همراه داشت که Defender آن را به‌درستی به‌عنوان درایور آسیب‌پذیر شناسایی و حذف می‌کند. در v9.2.1 هیچ اثری از WinRing0 نیست؛ فقط PawnIO امضاشده استفاده می‌شود و در زمان نصب نصب می‌گردد. فایل‌های برنامه امضای دیجیتال (Code Signing) ندارند؛ به همین دلیل ممکن است هنگام دانلود هشدار SmartScreen ببینید.

---

**Designed & developed by Amir Zarrabi** — [github.com/amir-osburne](https://github.com/amir-osburne)

Licensed under the [MIT License](LICENSE).
