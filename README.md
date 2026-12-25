# LumaLink — LED Controller

A Windows desktop app that sends screen colors to a Bluetooth LED strip. Dark interface, manual color controls, screen synchronization, calibration and optional audio-reactive lighting.

## Features

- HEX/RGB and HSV color selection, brightness, power, quick colors and saved colors.
- Bluetooth LE discovery and remembered connection for **ELK / Lotus Lamp-compatible RGB controllers** using writable characteristic `fff3`. Bluetooth devices using other protocols are shown as unsupported.
- Screen synchronization: average color, dominant color or edge colors; multiple monitors; smoothing; 15/30/60 target FPS.
- The app remains visible and usable while being excluded from its own screen capture. The actual scene behind the window supplies the colors. Requires Windows 10 version 2004 or later.
- **Disable preview** independently of LED synchronization. Preview encoding and image transfer stop when disabled or when the preview is not being viewed. Color analysis uses vectorized processing.
- Rounded window without side letterboxing; resize and maximize support.
- RGB channel ordering, calibration anchors, auto-connect, restore last color, turn off on exit, startup and tray controls.
- One app icon across the executable, taskbar, window, tray and interface.
- Russian and English main interface. Click **Version 1.0** in the footer for saved colors, calibration and audio-reactive lighting.

## Download and use

Download the Windows ZIP from **Releases**, extract it and run `LumaLink.exe`. Python is not needed for the packaged app; Windows WebView2 Runtime and a Bluetooth LE adapter are required.

1. Open **Devices / Устройства** and select **Find devices / Найти устройства**.
2. Connect a supported strip. No device addresses are bundled with the app.
3. Use **Color & brightness** or open **Synchronization** and press **Start capture**.
4. Disable preview and choose **15 FPS** for lower CPU use. Actual achieved FPS depends on your computer.

Settings, the chosen device and logs stay locally under `%LOCALAPPDATA%\LumaLink`. They are not uploaded or included in this repository. Only one app should control a strip at a time.

## Run from source

Use Python 3.11–3.13 on Windows:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe lumalink.py
```

## Build

```powershell
.\.venv\Scripts\python.exe -m pip install pyinstaller
.\build.ps1
```

The binary is written to `outputs\release\LumaLink.exe`. Set `LUMALINK_PYTHON` to use another Python executable. The build embeds the multi-size application icon and bundles local UI assets.

## Tests

```powershell
.\.venv\Scripts\python.exe -m unittest test_controller test_capture_guard test_color_processing test_preview test_startup -v
.\.venv\Scripts\python.exe lumalink.py --offline --qa --data-dir qa\native
.\.venv\Scripts\python.exe test_capture_native.py
```

Unit tests use an in-memory BLE transport. Native tests verify window exclusion using real overlapping colored windows: screen capture must see the background while the foreground remains visible and fully opaque. Native UI QA also covers controls, icons, window geometry and capture lifecycle. `benchmark_capture.py` records aggregate local CPU timings without saving desktop images.

## License and third-party assets

LumaLink code and original UI assets are available under the [MIT license](LICENSE). The Inter typeface is distributed under the SIL Open Font License in [web/assets/Inter-LICENSE.txt](web/assets/Inter-LICENSE.txt). Third-party Python dependencies retain their respective licenses.
