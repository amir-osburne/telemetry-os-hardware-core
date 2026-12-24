# TELEMETRY_OS // HARDWARE CORE v9.2

**A cyber-HUD desktop widget for Windows that shows live CPU / GPU / RAM / Disk telemetry, real hardware temperatures and honest camera/microphone indicators — in a compact, always-available tactical panel.**

Built by **Amir Zarrabi** · [@amir-osburne](https://github.com/amir-osburne)

![Platform](https://img.shields.io/badge/platform-Windows%2010%20%7C%2011-0078D6?logo=windows&logoColor=white)
![Python](https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white)
![UI](https://img.shields.io/badge/UI-tkinter%20%2B%20Pillow-2C5F8A)
![License](https://img.shields.io/badge/license-MIT-green)

<p align="center">
  <img src="assets/screenshot.png" alt="TELEMETRY_OS // HARDWARE CORE screenshot" width="356">
</p>

---

## Highlights

- **Live telemetry, four focused cards** — CPU, GPU, Memory and Storage, each with a big percentage readout, ring gauge, spec line, strip chart and micro-metrics (temp / load / power / clock / VRAM / fan / cache / IOPS / health).
- **Real hardware sensors** — a tiny elevated .NET helper built on **LibreHardwareMonitorLib 0.9.6 + PawnIO** reads real CPU package temperature, GPU temperature, fan, package power and clocks. If the UAC prompt is declined, the widget keeps running with real GPU temp via ATI ADL and smooth estimators for the rest.
- **Honest privacy indicators** — the `CAM` and `MIC` pills turn amber when a camera or microphone is actually in use:
  - **MIC** — detects active WASAPI capture sessions through Core Audio (works with any app: browser, WinMM recorder, etc.).
  - **CAM** — reads the Windows ConsentStore registry for active webcam access.
- **Cyber-HUD design** — tactical glass cards, glowing ring gauges, animated orbit ring, CRT-style strip charts, scanlines and alert borders — rendered at 30 fps with additive light layers at 2× resolution.
- **Incremental tile renderer** — the widget is split into ~29 independent image tiles, each redrawn and uploaded **only when its quantized state changes**. Decorative animations (GPU orbit, GPU waves, oscilloscope) are synchronized at a low update rate. This cut CPU usage from ~46–49 % of one core to an average ~17–20 % of one core (2–2.5× lower).
- **Practical desktop behaviour** — sits behind normal windows by default, draggable (position persists), hover tooltips show top processes per card, right-click menu for *Always on top* / *Exit*, single-instance mutex.
- **Zero runtime dependencies** — shipped as a single standalone `SystemMonitor.exe`; no Python installation needed.

## Download

Grab the latest build from the [**Releases**](../../releases/latest) page:

| File | Description |
| --- | --- |
| `SystemMonitor.exe` | Standalone portable executable (Windows 10/11 x64) |
| `SystemMonitor-Windows.zip` | Same executable + Persian README |
| `README.txt` | Persian user guide |

## Usage

1. Run `SystemMonitor.exe`.
2. Approve the **UAC** prompt for `SystemMonitorSensors.exe` once — this starts the elevated sensor helper (it exits automatically when the widget closes).
   - If you decline, the widget still works: GPU temperature is read through ATI ADL (AMD cards), while CPU temperature, fan, power and clocks fall back to load-based estimates.
3. The widget appears at its saved position, behind normal windows.
   - **Drag** to move it (position is remembered).
   - **Hover** over a card to see the top processes using that resource.
   - **Hover the top-right corner** for the close button; **right-click** for *Always on top* / *Exit*.

Configuration is stored in `%APPDATA%\TelemetryOS\config.json`; the helper writes sensor samples to `%LOCALAPPDATA%\TelemetryOS\sensors.json`.

## How it works

### Telemetry pipeline

| Source | What it provides |
| --- | --- |
| `psutil` | CPU utilisation (total + per-core), memory, disk I/O, network, process list |
| `PDH` (Performance Data Helper) | GPU engine utilisation, per-process GPU/disk counters, standby cache (via `ctypes`) |
| `ATI ADL` | Real AMD GPU temperature without elevation |
| Elevated helper (`sensors/`) | CPU package temp, GPU temp, fan, package power, clocks via LibreHardwareMonitor + PawnIO |
| WMI | CPU/GPU model, memory type & speed, disk model/health |
| Core Audio (WASAPI) | Active microphone capture sessions |
| ConsentStore registry | Active webcam access |

A background worker polls sensors about once per second; the UI eases displayed values with a delta-time EMA so numbers and graphs move smoothly without waiting for the next sample.

### Rendering pipeline

- All static chrome (cards, labels, bevels, scanlines, glows) is pre-rendered once into an RGB base canvas (`BASE`).
- Dynamic elements are drawn per frame as an **additive light layer** at 2× resolution, downsampled with `Image.reduce(2)` and added onto the base crop.
- With the **tiled renderer** (`_Tile` + `_ShiftDraw`), every gauge/graph/strip/alert border is its own small `PhotoImage` with a quantized state key. Unchanged tiles are skipped entirely, so in steady state only the oscilloscope, GPU orbit ring, GPU graph and any genuinely changing readouts cost anything.
- The 30 fps scheduler uses absolute deadlines plus `winmm.timeBeginPeriod(1)` to keep frame pacing steady.

### Privacy pills

- **MIC**: enumerates Windows audio capture sessions (`IAudioSessionManager2` via Core Audio COM) and lights up while any session is actually capturing.
- **CAM**: checks `HKCU\Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\webcam` timestamps for apps with a live camera session (registry latency ~1–2 s as Windows updates it).

## Build from source

Requirements: Windows 10/11 x64, Python 3.12+ with `pillow`, `psutil` and `pyinstaller`.

```bat
python -m pip install pillow psutil pyinstaller
build.bat
```

`build.bat` produces `release\SystemMonitor.exe` with PyInstaller (`--onefile --windowed`) and bundles `sensors\` via `--add-data`.

The elevated sensor helper is a single C# file (`sensors\SensorBridge.cs`) compiled against `LibreHardwareMonitorLib.dll` with the .NET Framework 4.x compiler:

```bat
csc.exe /nologo /target:winexe /optimize+ /r:LibreHardwareMonitorLib.dll /out:SystemMonitorSensors.exe SensorBridge.cs
```

## Project structure

```text
telemetry-os-hardware-core/
├─ monitor.py                  # full widget source (~3,300 lines)
├─ sensors/
│  ├─ SensorBridge.cs          # elevated helper source (LibreHardwareMonitor + PawnIO)
│  ├─ SystemMonitorSensors.exe # compiled helper
│  └─ *.dll                    # helper dependencies
├─ assets/
│  └─ screenshot.png
├─ build.bat                   # PyInstaller build script
├─ icon.ico
├─ LICENSE
└─ README.md
```

## Notes & limitations

- Built for Windows 10/11 x64. Some features (PDH counters, Core Audio, registry, ADL) are Windows-specific by design.
- Camera detection relies on Windows ConsentStore entries, so it follows Windows' own reporting (a short delay is normal).
- The sensor helper requires elevation only because hardware sensor access on modern Windows needs a signed kernel driver (PawnIO). The helper runs only while the widget is open.
- Third-party components bundled in `sensors/`: **LibreHardwareMonitorLib 0.9.6** (MPL-2.0) and **PawnIO** — see their respective licenses.

## فارسی

ویجت دسکتاپ ویندوز با ظاهر HUD سایبری که مصرف زندهٔ CPU، GPU، RAM و دیسک، دمای واقعی سخت‌افزار (از طریق برنامهٔ کمکی ارتقایافته با LibreHardwareMonitor + PawnIO) و وضعیت واقعی دوربین/میکروفون را نشان می‌دهد. خروجی نهایی یک فایل اجرایی مستقل (`SystemMonitor.exe`) بدون نیاز به نصب پایتون است. رندر ویجت کاشی‌ای/افزایشی است و فقط بخش‌های تغییریافته بازترسیم می‌شوند؛ در نتیجه مصرف CPU نسبت به نسخهٔ اولیه بیش از نصف کاهش یافته است.

---

**Designed & developed by Amir Zarrabi** — [github.com/amir-osburne](https://github.com/amir-osburne)

Licensed under the [MIT License](LICENSE).
