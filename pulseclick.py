"""
PulseClick - a modern auto clicker  (Windows / macOS / Linux-X11)

Run:      python pulseclick.py        (needs: pip install -r requirements.txt)
Hotkeys:  F6 = start / stop      Esc = cancel and reset
"""
import json
import math
import os
import platform
import queue
import random
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

try:
    import tkinter as tk
    from tkinter import messagebox
    import customtkinter as ctk
    from pynput import keyboard
    from pynput.mouse import Button, Controller as Mouse
except Exception as exc:  # missing package, no tkinter, or no usable display
    msg = (f"PulseClick could not start:\n\n{exc}\n\n"
           "Fix:\n  pip install -r requirements.txt\n"
           "  Linux also needs:  sudo apt install python3-tk\n"
           "  Linux needs an X11 session (Wayland is not supported).")
    if sys.stdout:
        print(msg)
    try:
        import tkinter as _tk
        from tkinter import messagebox
        _r = _tk.Tk()
        _r.withdraw()
        messagebox.showerror("PulseClick", msg)
        _r.destroy()
    except Exception:
        pass
    sys.exit(1)

BG, CARD, CARD2 = "#0B0B14", "#141425", "#1C1C33"
ACCENT, ACCENT_HOVER = "#7C5CFF", "#957BFF"
GREEN, RED = "#2EE6A6", "#FF5C7A"
TEXT, MUTED = "#EDEDFA", "#8888A8"

# Fonts differ per OS, so pick one that exists everywhere.
FONT = {"Windows": "Segoe UI", "Darwin": "Helvetica Neue"}.get(platform.system(), "DejaVu Sans")


def f(size, bold=False):
    return (FONT, size, "bold") if bold else (FONT, size)


def bolt(parent, size, bg):
    """Lightning-bolt logo drawn on a canvas (no emoji, so it renders on every OS)."""
    c = tk.Canvas(parent, width=size, height=size, bg=bg, highlightthickness=0)
    s = size / 100
    pts = [58, 0, 18, 56, 46, 56, 38, 100, 82, 40, 52, 40]
    c.create_polygon([p * s for p in pts], fill=ACCENT, outline="")
    return c


VERSION = "1.2.0"
MIN_CPS, MAX_CPS = 0.5, 200.0     # slider range, clicks per second (logarithmic)


def t_to_cps(t):
    return MIN_CPS * (MAX_CPS / MIN_CPS) ** (t / 100.0)


def cps_to_t(cps):
    cps = min(max(cps, MIN_CPS), MAX_CPS)
    return 100.0 * math.log(cps / MIN_CPS) / math.log(MAX_CPS / MIN_CPS)


def resource(name):
    """Path of a bundled file, both from source and inside the packaged .exe."""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, name)


if platform.system() == "Windows":   # own taskbar identity, so our icon shows (not Python's)
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("pulseclick.autoclicker")
    except Exception:
        pass

CONFIG_FILE = Path.home() / ".pulseclick.json"


def load_settings():
    try:
        return json.loads(CONFIG_FILE.read_text())
    except Exception:
        return {}


def save_settings(data):
    try:
        CONFIG_FILE.write_text(json.dumps(data))
    except Exception:
        pass


def _ps_quote(text):
    return "'" + text.replace("'", "''") + "'"


def create_desktop_shortcut():
    """Put a PulseClick launcher on the Desktop. Returns a message, raises on failure."""
    system = platform.system()
    frozen = getattr(sys, "frozen", False)           # True when running the packaged .exe
    cmd = [sys.executable] if frozen else [sys.executable, os.path.abspath(__file__)]
    workdir = os.path.dirname(cmd[-1])

    if system == "Windows":
        if frozen:
            # Copy the exe to a permanent place so deleting the download won't break the shortcut.
            home = os.path.join(os.environ.get("LOCALAPPDATA", str(Path.home())), "PulseClick")
            os.makedirs(home, exist_ok=True)
            dest = os.path.join(home, "PulseClick.exe")
            if os.path.normcase(os.path.abspath(sys.executable)) != os.path.normcase(dest):
                shutil.copy2(sys.executable, dest)
            target, args, workdir = dest, "", home
            icon = dest + ",0"                       # icon embedded in the exe
        else:
            pyw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
            target = pyw if os.path.exists(pyw) else sys.executable
            args = f'"{cmd[-1]}"'
            ico = resource("icon.ico")
            icon = (ico if os.path.exists(ico) else target) + ",0"
        ps = ("$d=[Environment]::GetFolderPath('Desktop');"
              "$s=(New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $d 'PulseClick.lnk'));"
              f"$s.TargetPath={_ps_quote(target)};$s.Arguments={_ps_quote(args)};"
              f"$s.WorkingDirectory={_ps_quote(workdir)};$s.IconLocation={_ps_quote(icon)};$s.Save()")
        subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
                       check=True, timeout=20, creationflags=0x08000000)  # no console flash
        return "Shortcut added to your Desktop."

    desktop = Path.home() / "Desktop"
    try:
        out = subprocess.run(["xdg-user-dir", "DESKTOP"], capture_output=True, text=True,
                             timeout=5).stdout.strip()
        if out:
            desktop = Path(out)
    except Exception:
        pass
    if not desktop.is_dir():
        raise RuntimeError("Desktop folder not found")
    quoted = " ".join(f'"{c}"' for c in cmd)
    if system == "Darwin":
        target = desktop / "PulseClick.command"
        target.write_text(f'#!/bin/bash\ncd "{workdir}"\n{quoted}\n')
    else:
        target = desktop / "PulseClick.desktop"
        target.write_text("[Desktop Entry]\nType=Application\nName=PulseClick\n"
                          f"Exec={quoted}\nPath={workdir}\nIcon={resource('icon.png')}\nTerminal=false\n")
    target.chmod(0o755)
    return "Shortcut added to your Desktop."


ctk.set_appearance_mode("dark")


class PulseClick(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("PulseClick")
        self.configure(fg_color=BG)
        self._fit_window()
        self.after(350, self._set_icon)
        self._set_alpha(0.0)

        self.events = queue.Queue()   # worker / hotkey threads -> UI thread
        self.running = self.counting = self._closing = False
        self.session = self._cd_id = 0
        self.active_cfg = None        # settings of the running session (live-adjustable)
        self.clicks = self._last_clicks = 0
        self._last_t = time.time()

        try:
            self.mouse, self.mouse_ok = Mouse(), True
        except Exception:
            self.mouse, self.mouse_ok = None, False
        try:
            self.hotkeys = keyboard.GlobalHotKeys({
                "<f6>": lambda: self.events.put("toggle"),
                "<esc>": lambda: self.events.put("cancel"),
            })
            self.hotkeys.start()
        except Exception:
            self.hotkeys = None
        self.hk = "   (F6)" if self.hotkeys else ""

        self._build_app()
        self._build_intro()
        self._fade_in()
        self.protocol("WM_DELETE_WINDOW", self._close)
        self.after(50, self._poll)

    # ------------------------------------------------------------ window
    def _fit_window(self):
        """Never taller than the screen (small laptops / high DPI scaling)."""
        try:
            scale = self._get_window_scaling()
        except Exception:
            scale = 1.0
        avail = self.winfo_screenheight() / scale - 90
        h = int(max(520, min(800, avail)))
        self.geometry(f"460x{h}")
        self.minsize(460, 520)
        self.resizable(False, True)

    def _set_icon(self):
        try:
            if platform.system() == "Windows":
                self.iconbitmap(resource("icon.ico"))
            else:
                self._icon_img = tk.PhotoImage(file=resource("icon.png"))
                self.iconphoto(True, self._icon_img)
        except Exception:
            pass

    def _set_alpha(self, a):
        try:  # some Linux window managers don't support transparency
            self.attributes("-alpha", a)
        except Exception:
            pass

    def _fade_in(self, a=0.0):
        if a < 1:
            self._set_alpha(a)
            self.after(15, lambda: self._fade_in(a + 0.06))
        else:
            self._set_alpha(1.0)

    # ------------------------------------------------------------- intro
    def _build_intro(self):
        self.intro = ctk.CTkFrame(self, fg_color=BG, corner_radius=0)
        self.intro.place(x=0, y=0, relwidth=1, relheight=1)
        bolt(self.intro, 76, BG).pack(pady=(70, 10))
        ctk.CTkLabel(self.intro, text="PulseClick", font=f(42, True), text_color=TEXT).pack()
        ctk.CTkLabel(self.intro, text="Precision auto clicking, beautifully simple.",
                     font=f(13), text_color=MUTED).pack(pady=(4, 28))
        for title, sub in [("Pinpoint timing", "Down to the millisecond"),
                           ("Human mode", "Randomised delay to feel natural"),
                           ("Global hotkeys", "F6 start / stop, Esc to cancel")]:
            row = ctk.CTkFrame(self.intro, fg_color=CARD, corner_radius=14)
            row.pack(padx=50, pady=5, fill="x")
            ctk.CTkFrame(row, width=4, fg_color=ACCENT, corner_radius=2).pack(
                side="left", fill="y", padx=(14, 12), pady=12)
            col = ctk.CTkFrame(row, fg_color="transparent")
            col.pack(side="left", pady=10)
            ctk.CTkLabel(col, text=title, font=f(14, True), text_color=TEXT).pack(anchor="w")
            ctk.CTkLabel(col, text=sub, font=f(11), text_color=MUTED).pack(anchor="w")
        self.intro_bar = ctk.CTkProgressBar(self.intro, width=300, height=6,
                                            progress_color=ACCENT, fg_color=CARD2)
        self.intro_bar.set(0)
        self.intro_bar.pack(pady=(34, 14))
        self.intro_btn = ctk.CTkButton(self.intro, text="Loading...", width=300, height=48,
                                       corner_radius=24, font=f(15, True), fg_color=CARD2,
                                       state="disabled", command=self._enter)
        self.intro_btn.pack()
        self._intro_step(0)

    def _enter(self):
        self.intro.destroy()
        self.after(500, self._first_run)

    def _first_run(self):
        """Once, offer to put a shortcut on the Desktop."""
        data = load_settings()
        if data.get("asked_shortcut") or self._closing:
            return
        if messagebox.askyesno("PulseClick", "Add a PulseClick shortcut to your Desktop?"):
            self.add_to_desktop()
        else:
            data["asked_shortcut"] = True
            save_settings(data)

    def add_to_desktop(self):
        try:
            self._hint(create_desktop_shortcut(), error=False)
        except Exception as exc:
            self._hint(f"Couldn't create shortcut: {exc}")
            return
        data = load_settings()
        data["asked_shortcut"] = True
        save_settings(data)

    def _intro_step(self, v):
        if self._closing or not self.intro.winfo_exists():
            return
        if v <= 1:
            self.intro_bar.set(v)
            self.after(18, lambda: self._intro_step(v + 0.02))
        else:
            self.intro_btn.configure(text="Get Started  ->", state="normal",
                                     fg_color=ACCENT, hover_color=ACCENT_HOVER)

    # --------------------------------------------------------------- app
    def _card(self, title):
        c = ctk.CTkFrame(self.body, fg_color=CARD, corner_radius=18)
        c.pack(padx=8, pady=6, fill="x")
        ctk.CTkLabel(c, text=title.upper(), font=f(10, True), text_color=MUTED).pack(
            anchor="w", padx=18, pady=(12, 4))
        return c

    def _entry(self, parent, label, default):
        fr = ctk.CTkFrame(parent, fg_color="transparent")
        fr.pack(side="left", expand=True, padx=6)
        e = ctk.CTkEntry(fr, width=82, height=40, justify="center", fg_color=CARD2,
                         border_width=0, font=f(16, True), text_color=TEXT)
        e.insert(0, default)
        e.bind("<KeyRelease>", self._on_fields)
        e.pack()
        ctk.CTkLabel(fr, text=label, font=f(10), text_color=MUTED).pack(pady=(2, 0))
        return e

    def _seg(self, parent, values, default):
        s = ctk.CTkSegmentedButton(parent, values=values, fg_color=CARD2, selected_color=ACCENT,
                                   selected_hover_color=ACCENT_HOVER, unselected_color=CARD2,
                                   unselected_hover_color="#26264A", font=f(12, True), height=36)
        s.set(default)
        return s

    def _build_app(self):
        # Header (top) and footer (bottom) are pinned; the settings in between scroll if needed.
        head = ctk.CTkFrame(self, fg_color="transparent")
        head.pack(padx=24, pady=(18, 4), fill="x", side="top")
        bolt(head, 26, BG).pack(side="left", padx=(0, 8))
        ctk.CTkLabel(head, text="PulseClick", font=f(22, True), text_color=TEXT).pack(side="left")
        ctk.CTkLabel(head, text=f"v{VERSION}", font=f(10), text_color=MUTED).pack(
            side="left", padx=(8, 0), pady=(8, 0))
        self.badge = ctk.CTkLabel(head, text="IDLE", font=f(11, True), text_color=MUTED,
                                  fg_color=CARD, corner_radius=12, width=104, height=26)
        self.badge.pack(side="right")

        # ---- SPEED: pinned under the header so it is always visible ----
        sp = ctk.CTkFrame(self, fg_color=CARD, corner_radius=18)
        sp.pack(padx=22, pady=(4, 6), fill="x", side="top")
        top = ctk.CTkFrame(sp, fg_color="transparent")
        top.pack(padx=18, pady=(12, 0), fill="x")
        ctk.CTkLabel(top, text="SPEED", font=f(10, True), text_color=MUTED).pack(side="left")
        self.speed_lbl = ctk.CTkLabel(top, text="10 / sec", text_color=ACCENT, font=f(20, True))
        self.speed_lbl.pack(side="right")
        self.speed = ctk.CTkSlider(sp, from_=0, to=100, number_of_steps=200, progress_color=ACCENT,
                                   button_color=ACCENT, button_hover_color=ACCENT_HOVER,
                                   fg_color=CARD2, command=self._on_speed)
        self.speed.set(cps_to_t(10))
        self.speed.pack(padx=18, pady=(6, 8), fill="x")
        row = ctk.CTkFrame(sp, fg_color="transparent")
        row.pack(padx=14, pady=(0, 12), fill="x")
        for name, cps in (("Slow", 2), ("Normal", 10), ("Fast", 30), ("Turbo", 100)):
            ctk.CTkButton(row, text=name, width=60, height=28, corner_radius=14, font=f(11, True),
                          fg_color=CARD2, hover_color="#26264A",
                          command=lambda c=cps: self._preset(c)).pack(side="left", expand=True, padx=3)

        foot = ctk.CTkFrame(self, fg_color="transparent")
        foot.pack(padx=22, pady=(4, 12), fill="x", side="bottom")
        stats = ctk.CTkFrame(foot, fg_color="transparent")
        stats.pack(fill="x", pady=(0, 8))
        self.st_total = self._stat(stats, "TOTAL CLICKS", "0", (0, 6))
        self.st_cps = self._stat(stats, "CLICKS / SEC", "0.0", (6, 0))
        self.go = ctk.CTkButton(foot, text=f"START{self.hk}", height=54, corner_radius=27,
                                font=f(17, True), fg_color=ACCENT, hover_color=ACCENT_HOVER,
                                command=self._button_start)
        self.go.pack(fill="x", pady=(0, 6))
        self.cancel_btn = ctk.CTkButton(foot, text="Cancel   (Esc)" if self.hotkeys else "Cancel",
                                        height=38, corner_radius=19, font=f(13, True),
                                        fg_color="transparent", border_width=2,
                                        border_color=CARD2, text_color=TEXT,
                                        text_color_disabled=MUTED, hover_color=CARD2,
                                        state="disabled", command=self.cancel)
        self.cancel_btn.pack(fill="x", pady=(0, 6))
        self.hint = ctk.CTkLabel(foot, text="", font=f(10), text_color=MUTED)
        self.hint.pack()
        self._default_hint()
        ctk.CTkButton(foot, text="Add shortcut to Desktop", height=24, width=170,
                      fg_color="transparent", hover_color=CARD2, text_color=ACCENT,
                      font=f(11, True), command=self.add_to_desktop).pack(pady=(2, 0))

        self.body = ctk.CTkScrollableFrame(self, fg_color="transparent",
                                           scrollbar_button_color=CARD2,
                                           scrollbar_button_hover_color=ACCENT)
        self.body.pack(padx=14, pady=0, fill="both", expand=True)

        c = self._card("Precise interval")
        row = ctk.CTkFrame(c, fg_color="transparent")
        row.pack(padx=12, pady=(0, 14))
        self.e_min = self._entry(row, "min", "0")
        self.e_sec = self._entry(row, "sec", "0")
        self.e_ms = self._entry(row, "ms", "100")

        c = self._card("Mouse")
        self.s_btn = self._seg(c, ["Left", "Middle", "Right"], "Left")
        self.s_btn.pack(padx=18, fill="x")
        self.s_type = self._seg(c, ["Single", "Double"], "Single")
        self.s_type.pack(padx=18, pady=(8, 14), fill="x")

        c = self._card("Repeat")
        self.s_rep = self._seg(c, ["Until stopped", "Fixed count"], "Until stopped")
        self.s_rep.pack(padx=18, fill="x")
        self.e_count = ctk.CTkEntry(c, height=36, fg_color=CARD2, border_width=0,
                                    placeholder_text="Number of clicks", justify="center")
        self.e_count.pack(padx=18, pady=(8, 14), fill="x")

        c = self._card("Human mode")
        top = ctk.CTkFrame(c, fg_color="transparent")
        top.pack(padx=18, fill="x")
        ctk.CTkLabel(top, text="Random delay variation", text_color=TEXT, font=f(12)).pack(side="left")
        self.jit_lbl = ctk.CTkLabel(top, text="0%", text_color=ACCENT, font=f(12, True))
        self.jit_lbl.pack(side="right")
        self.jitter = ctk.CTkSlider(c, from_=0, to=50, number_of_steps=50, progress_color=ACCENT,
                                    button_color=ACCENT, button_hover_color=ACCENT_HOVER,
                                    fg_color=CARD2,
                                    command=self._on_jitter)
        self.jitter.set(0)
        self.jitter.pack(padx=18, pady=(6, 14), fill="x")

        c = self._card("Window")
        self.topmost = ctk.CTkSwitch(c, text="Keep window on top", font=f(12), text_color=TEXT,
                                     progress_color=ACCENT, command=self._on_top)
        self.topmost.pack(anchor="w", padx=18, pady=(0, 14))

    def _stat(self, parent, label, value, pad):
        fr = ctk.CTkFrame(parent, fg_color=CARD, corner_radius=18)
        fr.pack(side="left", expand=True, fill="x", padx=pad)
        ctk.CTkLabel(fr, text=label, font=f(10, True), text_color=MUTED).pack(pady=(10, 0))
        v = ctk.CTkLabel(fr, text=value, font=f(26, True), text_color=TEXT)
        v.pack(pady=(0, 10))
        return v

    def _default_hint(self):
        if self._closing:
            return
        self.hint.configure(
            text=("Button start = 3s countdown. Esc cancels and resets." if self.hotkeys
                  else "Hotkeys unavailable here - use the buttons."),
            text_color=MUTED)

    def _hint(self, text, error=True):
        self.hint.configure(text=text, text_color=RED if error else MUTED)
        self.after(4000, self._default_hint)

    # ------------------------------------------------------------- logic
    @staticmethod
    def _parse(entry):
        """Blank -> 0, junk -> None, otherwise a clamped non-negative number."""
        raw = entry.get().strip()
        if not raw:
            return 0.0
        try:
            v = float(raw)
        except ValueError:
            return None
        return 0.0 if (v != v or v < 0) else min(v, 1e6)

    def _read_config(self):
        parts = [self._parse(e) for e in (self.e_min, self.e_sec, self.e_ms)]
        if None in parts:
            self._hint("Interval fields must be numbers.")
            return None
        interval = parts[0] * 60 + parts[1] + parts[2] / 1000
        if interval <= 0:
            self._hint("Interval must be greater than 0.")
            return None
        limit = 0
        if self.s_rep.get() == "Fixed count":
            try:
                limit = int(float(self.e_count.get()))
            except ValueError:
                limit = 0
            if limit < 1:
                self._hint("Enter a click count of 1 or more.")
                return None
        return dict(interval=interval, limit=limit, double=self.s_type.get() == "Double",
                    jitter=self.jitter.get() / 100,
                    button={"Left": Button.left, "Middle": Button.middle,
                            "Right": Button.right}[self.s_btn.get()])

    def _show_speed(self, interval):
        cps = 1.0 / interval
        self.speed_lbl.configure(text=(f"{cps:.0f} / sec" if cps >= 10 else
                                       f"{cps:.1f} / sec" if cps >= 1 else f"every {interval:.1f}s"))

    def _on_speed(self, value):
        """Slider -> interval fields + running session."""
        cps = t_to_cps(float(value))
        cps = max(round(cps) if cps >= 10 else round(cps, 1), MIN_CPS)
        interval = 1.0 / cps
        mins = int(interval // 60)
        rem = interval - mins * 60
        secs = int(rem)
        ms = round((rem - secs) * 1000)
        if ms >= 1000:
            ms, secs = ms - 1000, secs + 1
        for entry, val in zip((self.e_min, self.e_sec, self.e_ms), (mins, secs, ms)):
            entry.delete(0, "end")
            entry.insert(0, str(val))
        self._show_speed(interval)
        if self.active_cfg is not None:
            self.active_cfg["interval"] = interval

    def _preset(self, cps):
        self.speed.set(cps_to_t(cps))
        self._on_speed(self.speed.get())

    def _on_fields(self, _event=None):
        """Typing in the interval fields -> slider + running session."""
        parts = [self._parse(e) for e in (self.e_min, self.e_sec, self.e_ms)]
        if None in parts:
            return
        interval = parts[0] * 60 + parts[1] + parts[2] / 1000
        if interval <= 0:
            return
        self.speed.set(cps_to_t(1.0 / interval))
        self._show_speed(interval)
        if self.active_cfg is not None:
            self.active_cfg["interval"] = interval

    def _on_jitter(self, value):
        self.jit_lbl.configure(text=f"{int(value)}%")
        if self.active_cfg is not None:
            self.active_cfg["jitter"] = value / 100

    def _on_top(self):
        try:
            self.attributes("-topmost", bool(self.topmost.get()))
        except Exception:
            pass

    def toggle(self):                 # F6
        if self.running or self.counting:
            self.stop()
        else:
            self.start(0)

    def _button_start(self):          # on-screen button
        if self.running or self.counting:
            self.stop()
        else:
            self.start(3)

    def start(self, countdown):
        if not self.mouse_ok:
            self._hint("Mouse control isn't available (Linux needs X11, not Wayland).")
            return
        cfg = self._read_config()
        if cfg is None:
            return
        if countdown:
            self.counting = True
            self._cd_id += 1
            self._set_cancel(True)
            self._countdown(countdown, cfg, self._cd_id)
        else:
            self._begin(cfg)

    def _countdown(self, n, cfg, token):
        if token != self._cd_id or not self.counting:
            return
        if n > 0:
            self.go.configure(text=f"Starting in {n}...  click to abort", fg_color=CARD2)
            self.after(1000, lambda: self._countdown(n - 1, cfg, token))
        else:
            self.counting = False
            self._begin(cfg)

    def _begin(self, cfg):
        self.session += 1
        sid = self.session
        self.clicks = self._last_clicks = 0
        self.active_cfg = cfg
        self.running = True
        self._set_cancel(True)
        self.badge.configure(text="CLICKING", text_color=GREEN)
        self.go.configure(text=f"STOP{self.hk}", fg_color=RED, hover_color="#FF7F96")
        threading.Thread(target=self._worker, args=(cfg, sid), daemon=True).start()

    def stop(self):
        """Pause: keeps the click count."""
        self.running = self.counting = False
        self.session += 1
        self._cd_id += 1
        self.active_cfg = None
        self._reset_ui()

    def cancel(self):
        """Abort a countdown or session and reset the counters."""
        if not (self.running or self.counting):
            return
        self.stop()
        self.clicks = self._last_clicks = 0

    def _set_cancel(self, enabled):
        self.cancel_btn.configure(state="normal" if enabled else "disabled",
                                  border_color=RED if enabled else CARD2)

    def _reset_ui(self):
        self._set_cancel(False)
        self.badge.configure(text="IDLE", text_color=MUTED)
        self.go.configure(text=f"START{self.hk}", fg_color=ACCENT, hover_color=ACCENT_HOVER)

    def _worker(self, cfg, sid):
        """Runs in a background thread. Never touches Tk; talks to the UI via the queue."""
        try:
            while self.running and self.session == sid:
                self.mouse.click(cfg["button"], 2 if cfg["double"] else 1)
                if self.session != sid:
                    return
                self.clicks += 1
                if cfg["limit"] and self.clicks >= cfg["limit"]:
                    self.events.put(("done", sid))
                    return
                last = time.perf_counter()
                factor = 1 + random.uniform(-cfg["jitter"], cfg["jitter"])
                while self.running and self.session == sid:
                    remaining = last + max(cfg["interval"] * factor, 0.001) - time.perf_counter()
                    if remaining <= 0:      # cfg["interval"] is re-read each tick = live speed
                        break
                    time.sleep(min(0.005, remaining))
        except Exception as exc:
            self.events.put(("error", sid, str(exc)))

    def _poll(self):
        if self._closing:
            return
        try:
            while True:
                ev = self.events.get_nowait()
                if ev == "toggle":
                    self.toggle()
                elif ev == "cancel":
                    self.cancel()
                elif ev[0] == "done" and ev[1] == self.session:
                    self.running = False
                    self.active_cfg = None
                    self._reset_ui()
                elif ev[0] == "error" and ev[1] == self.session:
                    self.stop()
                    self._hint(f"Click failed: {ev[2]} (check OS permissions)")
        except queue.Empty:
            pass
        now = time.time()
        if now - self._last_t >= 0.5:
            cps = (self.clicks - self._last_clicks) / (now - self._last_t) if self.running else 0.0
            self.st_cps.configure(text=f"{max(cps, 0):.1f}")
            self._last_clicks, self._last_t = self.clicks, now
        self.st_total.configure(text=f"{self.clicks:,}")
        self.after(50, self._poll)

    def _close(self):
        self._closing = True
        self.running = self.counting = False
        if self.hotkeys:
            try:
                self.hotkeys.stop()
            except Exception:
                pass
        self.destroy()


if __name__ == "__main__":
    if "--shortcut" in sys.argv:
        try:
            print(create_desktop_shortcut())
            _d = load_settings()
            _d["asked_shortcut"] = True
            save_settings(_d)
        except Exception as exc:
            print(f"Could not create shortcut: {exc}")
            sys.exit(1)
        sys.exit(0)
    PulseClick().mainloop()
