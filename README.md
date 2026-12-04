# PulseClick

A modern, good-looking auto clicker for the desktop, built with Python.

## Features
- **Speed slider (1-100 clicks/sec)** you can drag while it is clicking, plus a millisecond-precise interval
- Left / middle / right button, single or double click
- Repeat until stopped, or a fixed number of clicks
- Human mode: randomised delay variation
- Hotkeys: **F6** start / stop, **Esc** cancel and reset (also a Cancel button)
- Live click counter and clicks-per-second
- One-click **Desktop shortcut** (offered on first launch) and a *keep window on top* switch

## Easiest way to run

| System  | Do this |
|---------|---------|
| Windows | Download `PulseClick.exe` from [Releases](../../releases), or install Python and double-click `run.bat` |
| macOS   | Install Python from python.org, then in Terminal: `bash run.sh` |
| Linux   | `sudo apt install python3-tk python3-venv` then `bash run.sh` |

Or manually:
```bash
pip install -r requirements.txt
python pulseclick.py
```

## Platform notes
- **Windows:** the `.exe` is unsigned, so SmartScreen may warn. Click *More info -> Run anyway*.
  Some games run as admin; if clicks do nothing there, run PulseClick as admin too.
- **macOS:** open *System Settings -> Privacy & Security* and enable your terminal (or Python) under
  **Accessibility** and **Input Monitoring**, otherwise clicks and hotkeys silently do nothing.
  Restart the app after granting.
- **Linux:** needs an **X11** session. Wayland blocks synthetic clicks and global hotkeys
  (choose "Ubuntu on Xorg" / "X11" at the login screen).

## Troubleshooting
- *Nothing happens when I start:* see the platform notes above (permissions).
- *F6 / Esc don't work:* hotkeys need the same permissions; the on-screen buttons always work.
- *"Hotkeys unavailable" shown at the bottom:* the OS refused the key listener; use the buttons.

## Disclaimer
Some games and apps prohibit auto clickers. Use responsibly.
