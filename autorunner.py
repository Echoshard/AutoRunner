import os
import sys
import subprocess

# Self-healing dependency check and auto-installer
try:
    from PIL import Image, ImageDraw
    import pystray
    from pynput import keyboard, mouse
except ImportError:
    print("[AutoRunner] Missing dependencies globally. Installing via pip...")
    try:
        subprocess.check_call([sys.executable, "-m", "pip", "install", "pynput", "pystray", "Pillow"])
        print("[AutoRunner] Dependencies installed successfully! Booting application...")
        from PIL import Image, ImageDraw
        import pystray
        from pynput import keyboard, mouse
    except Exception as e:
        print(f"[AutoRunner] Critical Error: Failed to automatically install dependencies: {e}")
        print("Please run your Command Prompt as Administrator and manually run:")
        print("  pip install pynput pystray Pillow")
        input("Press Enter to exit...")
        sys.exit(1)

import time
import argparse
import logging
import threading
import queue
import json
import tempfile
from pathlib import Path
import tkinter as tk
from tkinter import ttk
from single_instance import SingleInstance, restore_existing_window

# Define paths and log settings
LOG_FILE = "autorunner.log"
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] (%(threadName)s) - %(message)s',
    handlers=[
        logging.FileHandler(LOG_FILE, encoding='utf-8'),
        logging.StreamHandler(sys.stdout)
    ]
)

# Startup Behavior Configuration
SHOW_GUI_ON_STARTUP = True

# Common key preset mappings: Display Name -> Key value / object
KEY_PRESETS = {
    "W (Standard Forward)": "w",
    "Up Arrow": keyboard.Key.up,
    "Down Arrow": keyboard.Key.down,
    "Left Arrow": keyboard.Key.left,
    "Right Arrow": keyboard.Key.right,
    "Shift (Sprint)": keyboard.Key.shift,
    "Space (Jump/Action)": keyboard.Key.space,
    "E (Interact)": "e",
    "Q (Special)": "q",
    "R (Reload)": "r",
    "F (Action)": "f",
    "Z (Crawl/Prone)": "z",
    "C (Crouch)": "c",
}

MOUSE_TOGGLE_PRESETS = {
    "Mouse 4 or 5": (mouse.Button.x1, mouse.Button.x2),
    "Mouse 4 only": (mouse.Button.x1,),
    "Mouse 5 only": (mouse.Button.x2,),
    "Disabled": (),
}

ACTIVATION_MODES = ('None', 'Triple W', 'MouseClick', 'Both')

class AutoRunnerApp:
    def __init__(self, default_timeout=300.0, default_key='w', settings_path=None):
        self.settings_path = Path(settings_path) if settings_path is not None else (
            Path(sys.executable if getattr(sys, 'frozen', False) else __file__).resolve().parent
            / 'autorunner.settings.json'
        )
        settings = self.load_settings(self.settings_path)
        self.lock = threading.RLock()
        self.running = True
        self.ui_tasks = queue.SimpleQueue()
        self.input_events = queue.SimpleQueue()
        self.mouse_hold_active = False
        self.mouse_hold_pending = False
        self.mouse_hold_end_time = 0.0
        self.mouse_click_timestamps = []
        self.left_button_down = False
        self.mouse_hold_enabled = settings.get('mouse_hold_enabled', True)
        self.activation_mode = settings.get('activation_mode', 'MouseClick')
        self.selected_mouse_toggle = settings.get('mouse_toggle', 'Mouse 4 or 5')
        self.autorun_mouse_buttons = (MOUSE_TOGGLE_PRESETS[self.selected_mouse_toggle]
                                     if self.activation_mode in ('MouseClick', 'Both') else ())
        self.side_buttons_down = set()
        
        # State variables
        self.autorun_active = False
        self.hold_shift_enabled = settings.get('hold_shift', False)
        self.keyboard_shortcuts_enabled = self.activation_mode in ('Triple W', 'Both')
        self.shift_held = False
        self.key_press_timestamps = []
        self.physically_down_keys = set()
        self.stop_timer_end_time = 0.0
        
        # Event for persistent key-holding worker thread
        self.hold_worker_event = threading.Event()
        
        # Adjustable Configurations (synced with GUI)
        self.autorun_timeout = settings.get('timeout_seconds', default_timeout)
        self.presses_required = 3
        self.autorun_key = settings.get('autorun_key', default_key)
        self.is_recording_key = False
        
        # IO Controllers
        self.keyboard_controller = keyboard.Controller()
        self.mouse_controller = mouse.Controller()
        self.listener = None
        self.mouse_listener = None
        self.icon = None
        
        # Static brand icon for system tray
        logging.info("Generating system tray icon...")
        self.app_icon_image = self.create_status_icon(active=False)
        
        # Tkinter UI Main Window Setup
        self.root = tk.Tk()
        self.root.title("AutoRunner Panel")
        self.root.geometry("440x580")
        self.root.resizable(False, False)
        self.root.configure(bg="#121212")
        
        # Pre-allocated HUD Overlay Toast
        self.toast_window = None
        self.toast_label = None
        self.toast_border = None
        self.toast_hide_timer_id = None
        
        # Intercept window close button (X) to hide to tray instead of exiting
        self.root.protocol("WM_DELETE_WINDOW", self.hide_window)
        
        # GUI variables
        self.status_var = tk.StringVar(value="IDLE")
        self.timer_var = tk.StringVar(value="Not running")
        self.timeout_var = tk.IntVar(value=int(self.autorun_timeout))
        self.show_overlay_var = tk.BooleanVar(value=settings.get('show_overlay', True))
        self.hold_shift_var = tk.BooleanVar(value=self.hold_shift_enabled)
        self.activation_mode_var = tk.StringVar(value=self.activation_mode)
        self.current_key_display_var = tk.StringVar(value=self.get_key_display_name())
        self.preset_var = tk.StringVar(value=next((name for name, key in KEY_PRESETS.items() if key == self.autorun_key), 'Select preset...'))
        self.mouse_enabled_var = tk.BooleanVar(value=self.mouse_hold_enabled)
        self.mouse_toggle_var = tk.StringVar(value=settings.get('mouse_toggle', 'Mouse 4 or 5'))
        self.mouse_status_var = tk.StringVar(value="Left mouse: ready (triple-click to hold)")
        
        # Build layout & create pre-allocated toast
        self.build_gui()
        self.init_overlay_toast()
        for variable in (self.timeout_var, self.show_overlay_var,
                         self.hold_shift_var, self.activation_mode_var,
                         self.mouse_enabled_var, self.mouse_toggle_var):
            variable.trace_add('write', self.save_settings)
        self.save_settings()
        
        # Control window startup visibility
        if not SHOW_GUI_ON_STARTUP:
            self.root.withdraw()
            logging.info("Starting minimized to system tray (hidden panel).")
        else:
            logging.info("Starting with Settings Panel visible.")
        
        # Start the persistent background key hold worker thread (sleeps until activated)
        self.hold_thread = threading.Thread(target=self._persistent_key_hold_worker, name="KeyHoldWorker", daemon=True)
        self.hold_thread.start()
        logging.info("Persistent KeyHoldWorker thread initialized.")
        
        # Start periodic GUI updater loop
        self.update_gui_loop()

    def post_ui(self, callback):
        """Never call Tk from a hook/worker thread, especially while holding lock."""
        self.ui_tasks.put(callback)

    @staticmethod
    def encode_key(key):
        if isinstance(key, keyboard.Key):
            return {'type': 'special', 'value': key.name}
        if isinstance(key, str):
            return {'type': 'char', 'value': key}
        if getattr(key, 'char', None) is not None:
            return {'type': 'char', 'value': key.char}
        return {'type': 'vk', 'value': key.vk}

    @staticmethod
    def load_settings(path):
        """Validate each saved preference; never restore active input holds."""
        try:
            data = json.loads(Path(path).read_text(encoding='utf-8'))
        except FileNotFoundError:
            return {}
        except (OSError, ValueError):
            logging.exception('Could not load settings; using defaults')
            return {}
        if not isinstance(data, dict):
            return {}
        settings = {}
        if isinstance(data.get('activation_mode'), str) and data['activation_mode'] in ACTIVATION_MODES:
            settings['activation_mode'] = data['activation_mode']
        for name in ('hold_shift', 'mouse_hold_enabled', 'show_overlay'):
            if type(data.get(name)) is bool:
                settings[name] = data[name]
        timeout = data.get('timeout_seconds')
        if type(timeout) in (int, float) and 10 <= timeout <= 600:
            settings['timeout_seconds'] = timeout
        if isinstance(data.get('mouse_toggle'), str) and data['mouse_toggle'] in MOUSE_TOGGLE_PRESETS:
            settings['mouse_toggle'] = data['mouse_toggle']
        key = data.get('autorun_key')
        if isinstance(key, dict):
            value = key.get('value')
            if key.get('type') == 'char' and isinstance(value, str) and len(value) == 1:
                settings['autorun_key'] = value
            elif key.get('type') == 'special' and isinstance(value, str) and value in keyboard.Key.__members__:
                settings['autorun_key'] = keyboard.Key[value]
            elif key.get('type') == 'vk' and type(value) is int and 0 < value <= 255:
                settings['autorun_key'] = keyboard.KeyCode.from_vk(value)
        return settings

    def save_settings(self, *args):
        """Tk variable traces save UI choices immediately, on the main thread."""
        with self.lock:
            key = self.encode_key(self.autorun_key)
        data = {
            'autorun_key': key,
            'timeout_seconds': self.timeout_var.get(),
            'hold_shift': self.hold_shift_var.get(),
            'activation_mode': self.activation_mode_var.get(),
            'mouse_hold_enabled': self.mouse_enabled_var.get(),
            'mouse_toggle': self.mouse_toggle_var.get(),
            'show_overlay': self.show_overlay_var.get(),
        }
        temporary_path = None
        try:
            with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8',
                                             dir=self.settings_path.parent, delete=False) as stream:
                temporary_path = Path(stream.name)
                json.dump(data, stream, indent=2, ensure_ascii=True)
                stream.write('\n')
            os.replace(temporary_path, self.settings_path)
        except OSError:
            logging.exception('Could not save settings to %s', self.settings_path)
        finally:
            if temporary_path is not None and temporary_path.exists():
                temporary_path.unlink()

    def get_canonical_key(self, key):
        """Converts any pynput Key or string into a standardized, comparable object."""
        if key is None:
            return None
        if isinstance(key, str):
            return key.lower()
        if hasattr(key, 'char') and key.char is not None:
            return key.char.lower()
        if hasattr(key, 'name') and key.name is not None:
            name = key.name.lower()
            if name in ('shift_l', 'shift_r'):
                return 'shift'
            if name in ('ctrl_l', 'ctrl_r'):
                return 'ctrl'
            if name in ('alt_l', 'alt_r'):
                return 'alt'
            return name
        return key

    def get_key_display_name(self, k=None):
        """Returns a user-friendly string representation of any key."""
        if k is None:
            k = self.autorun_key
        if isinstance(k, keyboard.Key):
            name_map = {
                keyboard.Key.up: "UP ARROW",
                keyboard.Key.down: "DOWN ARROW",
                keyboard.Key.left: "LEFT ARROW",
                keyboard.Key.right: "RIGHT ARROW",
                keyboard.Key.space: "SPACE",
                keyboard.Key.shift: "SHIFT",
                keyboard.Key.shift_l: "SHIFT",
                keyboard.Key.shift_r: "SHIFT",
                keyboard.Key.ctrl: "CTRL",
                keyboard.Key.ctrl_l: "CTRL",
                keyboard.Key.ctrl_r: "CTRL",
                keyboard.Key.alt: "ALT",
                keyboard.Key.tab: "TAB",
                keyboard.Key.caps_lock: "CAPS LOCK",
                keyboard.Key.enter: "ENTER",
                keyboard.Key.backspace: "BACKSPACE",
                keyboard.Key.esc: "ESC",
            }
            return name_map.get(k, k.name.upper().replace('_', ' '))
        if isinstance(k, str):
            str_map = {
                "up": "UP ARROW",
                "down": "DOWN ARROW",
                "left": "LEFT ARROW",
                "right": "RIGHT ARROW",
                "space": "SPACE",
                "shift": "SHIFT",
                "ctrl": "CTRL",
                "alt": "ALT",
                "tab": "TAB",
                "esc": "ESC",
            }
            return str_map.get(k.lower(), k.upper())
        if hasattr(k, 'char') and k.char:
            return k.char.upper()
        if hasattr(k, 'name') and k.name:
            return k.name.upper().replace('_', ' ')
        return str(k).upper()

    def matches_key(self, pressed, target):
        """Checks if a pressed pynput key event matches a target key (char or Key object)."""
        c_pressed = self.get_canonical_key(pressed)
        c_target = self.get_canonical_key(target)
        if c_pressed is None or c_target is None:
            return False
        return c_pressed == c_target

    @staticmethod
    def create_status_icon(active=False):
        """Generates a high-quality 64x64 RGBA status icon dynamically using Pillow."""
        width, height = 64, 64
        image = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        draw = ImageDraw.Draw(image)
        
        if active:
            draw.ellipse([2, 2, 62, 62], fill=(46, 204, 113, 30), outline=(46, 204, 113, 100), width=1)
            draw.ellipse([6, 6, 58, 58], fill=(39, 174, 96, 255), outline=(46, 204, 113, 255), width=3)
            color_symbol = (255, 255, 255, 255)
            draw.ellipse([46, 44, 52, 50], fill=(255, 255, 255, 255), outline=(46, 204, 113, 255), width=1)
        else:
            draw.ellipse([2, 2, 62, 62], fill=(52, 73, 94, 20), outline=(52, 73, 94, 80), width=1)
            draw.ellipse([6, 6, 58, 58], fill=(44, 62, 80, 255), outline=(127, 140, 141, 255), width=3)
            color_symbol = (189, 195, 199, 255)
            draw.ellipse([46, 44, 52, 50], fill=(127, 140, 141, 255), outline=(127, 140, 141, 255), width=1)
            
        draw.line([(18, 22), (25, 42), (32, 28), (39, 42), (46, 22)], fill=color_symbol, width=4, joint="round")
        return image

    def init_overlay_toast(self):
        """Initializes a single, pre-allocated HUD toast window on the Tkinter main thread."""
        try:
            self.toast_window = tk.Toplevel(self.root)
            self.toast_window.overrideredirect(True)
            self.toast_window.attributes("-topmost", True)
            self.toast_window.attributes("-alpha", 0.88)
            self.toast_window.configure(bg="#121212")
            
            screen_width = self.root.winfo_screenwidth()
            screen_height = self.root.winfo_screenheight()
            width = 270
            height = 46
            x = screen_width - width - 30
            y = screen_height - height - 80
            self.toast_window.geometry(f"{width}x{height}+{x}+{y}")
            
            self.toast_border = tk.Frame(self.toast_window, bg="#2ecc71", bd=2)
            self.toast_border.pack(fill="both", expand=True)
            
            content_frame = tk.Frame(self.toast_border, bg="#121212")
            content_frame.pack(fill="both", expand=True, padx=2, pady=2)
            
            self.toast_label = tk.Label(
                content_frame, text="", font=("Segoe UI", 10, "bold"),
                fg="#ffffff", bg="#121212"
            )
            self.toast_label.pack(fill="both", expand=True)
            
            # Start hidden
            self.toast_window.withdraw()
        except Exception as e:
            logging.error(f"Failed to initialize overlay toast: {e}")

    def show_overlay_toast(self, text, color):
        """Schedules showing the pre-allocated toast safely on the Tkinter main thread."""
        self.post_ui(lambda: self._update_toast_ui(text, color))

    def _update_toast_ui(self, text, color):
        """Updates and displays the pre-allocated toast window."""
        try:
            if not self.show_overlay_var.get():
                return
            if self.toast_hide_timer_id is not None:
                self.root.after_cancel(self.toast_hide_timer_id)
                self.toast_hide_timer_id = None
                
            if self.toast_window and self.toast_window.winfo_exists():
                self.toast_border.config(bg=color)
                self.toast_label.config(text=text)
                self.toast_window.deiconify()
                self.toast_window.lift()
                self.toast_hide_timer_id = self.root.after(1500, self._hide_toast)
        except Exception as e:
            logging.error(f"Error updating overlay toast: {e}")

    def _hide_toast(self):
        """Hides the toast window safely."""
        try:
            self.toast_hide_timer_id = None
            if self.toast_window and self.toast_window.winfo_exists():
                self.toast_window.withdraw()
        except Exception as e:
            logging.error(f"Error hiding toast window: {e}")

    def build_gui(self):
        """Constructs the compact dark-themed control panel."""
        # 1. Main Header
        header_frame = tk.Frame(self.root, bg="#121212", pady=6)
        header_frame.pack(fill="x")
        
        title_label = tk.Label(
            header_frame, text="AUTORUNNER", font=("Segoe UI", 14, "bold"),
            fg="#ffffff", bg="#121212"
        )
        title_label.pack()
        
        divider = tk.Frame(self.root, height=1, bg="#2c3e50")
        divider.pack(fill="x", padx=20)
        
        # 2. Monitor Panel (Status, Countdown)
        monitor_frame = tk.Frame(self.root, bg="#1e1e1e", bd=1, relief="solid", highlightbackground="#2c3e50")
        monitor_frame.pack(fill="x", padx=20, pady=10)
        
        self.status_disp = tk.Label(
            monitor_frame, textvariable=self.status_var, font=("Segoe UI", 15, "bold"),
            fg="#95a5a6", bg="#1e1e1e"
        )
        self.status_disp.pack(anchor="w", padx=10, pady=(5, 0))
        
        self.timer_disp = tk.Label(
            monitor_frame, textvariable=self.timer_var, font=("Segoe UI", 9),
            fg="#ecf0f1", bg="#1e1e1e"
        )
        self.timer_disp.pack(anchor="w", padx=10, pady=(0, 5))

        # 3. Settings Control Panel
        controls_frame = tk.Frame(self.root, bg="#121212")
        controls_frame.pack(fill="both", expand=True, padx=20)
        
        # Section: Key Picker
        lbl_key_title = tk.Label(
            controls_frame, text="Autorun Key to Hold / Trigger:", 
            font=("Segoe UI", 9, "bold"), fg="#ffffff", bg="#121212"
        )
        lbl_key_title.pack(anchor="w", pady=(4, 2))
        
        key_box_frame = tk.Frame(controls_frame, bg="#1e1e1e", bd=1, relief="solid", highlightbackground="#34495e")
        key_box_frame.pack(fill="x", pady=(0, 4))
        
        # Current Key Badge
        self.key_badge = tk.Label(
            key_box_frame, textvariable=self.current_key_display_var,
            font=("Segoe UI", 12, "bold"), fg="#3498db", bg="#2c3e50",
            padx=12, pady=4, relief="ridge", bd=1
        )
        self.key_badge.pack(side="left", padx=10, pady=4)
        
        # Pick Key Button
        self.btn_pick_key = tk.Button(
            key_box_frame, text="Pick Any Key", font=("Segoe UI", 8, "bold"),
            bg="#2c3e50", fg="#ffffff", activebackground="#34495e", activeforeground="#ffffff",
            relief="flat", bd=0, padx=10, pady=5, cursor="hand2", command=self.start_key_recording
        )
        self.btn_pick_key.pack(side="left", padx=4, pady=4)
        
        # Preset Dropdown menu
        preset_names = list(KEY_PRESETS.keys())
        self.combo_presets = ttk.Combobox(
            key_box_frame, textvariable=self.preset_var, values=preset_names,
            state="readonly", width=16, font=("Segoe UI", 8)
        )
        self.combo_presets.pack(side="right", padx=10, pady=4)
        self.combo_presets.bind("<<ComboboxSelected>>", self.on_preset_selected)
        
        self.chk_hold_shift = tk.Checkbutton(
            controls_frame, text="Hold Shift with autorun (sprint)",
            variable=self.hold_shift_var, command=self.on_hold_shift_changed,
            font=("Segoe UI", 9), bg="#121212", fg="#ffffff",
            selectcolor="#1e1e1e", activebackground="#121212",
            activeforeground="#ffffff", highlightthickness=0, bd=0,
        )
        self.chk_hold_shift.pack(anchor="w", pady=(2, 4))

        activation_frame = tk.Frame(controls_frame, bg="#121212")
        activation_frame.pack(fill="x", pady=(2, 6))
        tk.Label(activation_frame, text="Autorun shortcut:", font=("Segoe UI", 9),
                 bg="#121212", fg="#ffffff").pack(side="left")
        self.activation_combo = ttk.Combobox(
            activation_frame, textvariable=self.activation_mode_var,
            values=ACTIVATION_MODES, state="readonly", width=17,
        )
        self.activation_combo.pack(side="right")
        self.activation_combo.bind('<<ComboboxSelected>>', self.on_activation_mode_changed)

        sliders = tk.Frame(controls_frame, bg="#121212")
        sliders.pack(fill="x")
        sliders.columnconfigure(0, weight=1, uniform="settings")
        sliders.columnconfigure(1, weight=1, uniform="settings")
        timeout_frame = tk.Frame(sliders, bg="#121212")
        timeout_frame.grid(row=0, column=0, columnspan=2, sticky="ew")

        toggle_frame = tk.Frame(controls_frame, bg="#121212")
        toggle_frame.pack(fill="x", pady=(8, 2))
        tk.Label(
            toggle_frame, text="Mouse button:", font=("Segoe UI", 9),
            fg="#ffffff", bg="#121212",
        ).pack(side="left")
        toggle_combo = ttk.Combobox(
            toggle_frame, textvariable=self.mouse_toggle_var,
            values=list(MOUSE_TOGGLE_PRESETS), state="readonly", width=17,
        )
        toggle_combo.pack(side="right")
        toggle_combo.bind("<<ComboboxSelected>>", self.on_mouse_toggle_changed)

        # Slide 2: Timeout Value (10s - 600s)
        lbl_timeout_title = tk.Label(
            timeout_frame, text="Auto-stop (seconds):", 
            font=("Segoe UI", 9, "bold"), fg="#ffffff", bg="#121212"
        )
        lbl_timeout_title.pack(anchor="w", pady=(4, 2))
        
        self.scale_timeout = tk.Scale(
            timeout_frame, from_=10, to=600, orient="horizontal", resolution=10,
            variable=self.timeout_var, bg="#1e1e1e", fg="#ffffff",
            highlightthickness=0, troughcolor="#2c3e50", activebackground="#3498db",
            command=self.on_timeout_changed
        )
        self.scale_timeout.pack(fill="x")
        
        # Overlay Toggle Checkbox
        self.chk_overlay = tk.Checkbutton(
            controls_frame, text="Show status overlay", 
            variable=self.show_overlay_var, font=("Segoe UI", 8),
            bg="#121212", fg="#ffffff", selectcolor="#1e1e1e",
            activebackground="#121212", activeforeground="#ffffff",
            highlightthickness=0, bd=0
        )
        self.chk_overlay.pack(anchor="w", pady=(8, 2))

        tk.Checkbutton(
            controls_frame, text="Triple-click left mouse to hold; click once to release",
            variable=self.mouse_enabled_var, command=self.on_mouse_enabled_changed,
            font=("Segoe UI", 9), bg="#121212", fg="#ffffff",
            selectcolor="#1e1e1e", activebackground="#121212",
            activeforeground="#ffffff", highlightthickness=0, bd=0,
        ).pack(anchor="w", pady=(4, 2))
        tk.Label(
            controls_frame, textvariable=self.mouse_status_var,
            font=("Segoe UI", 9), fg="#2ecc71", bg="#121212",
        ).pack(anchor="w", pady=(2, 4))
        tk.Label(
            controls_frame, text="Escape releases all holds. Auto-stop applies to all.",
            font=("Segoe UI", 9), fg="#95a5a6", bg="#121212",
        ).pack(anchor="w", pady=(0, 4))
        tk.Button(
            controls_frame, text="Release All Holds (Esc)", command=self.stop_all,
            bg="#c0392b", fg="#ffffff", relief="flat", pady=6,
        ).pack(fill="x", pady=4)
        
        # 4. Action Buttons Footer
        footer_frame = tk.Frame(self.root, bg="#121212")
        footer_frame.pack(fill="x", side="bottom", padx=20, pady=10)
        
        btn_hide = tk.Button(
            footer_frame, text="Minimize to Tray", font=("Segoe UI", 9, "bold"),
            bg="#2980b9", fg="#ffffff", activebackground="#3498db", activeforeground="#ffffff",
            relief="flat", bd=0, padx=12, pady=6, cursor="hand2", command=self.hide_window
        )
        btn_hide.pack(side="left", fill="x", expand=True, padx=(0, 5))
        
        btn_quit = tk.Button(
            footer_frame, text="Quit Application", font=("Segoe UI", 9, "bold"),
            bg="#c0392b", fg="#ffffff", activebackground="#e74c3c", activeforeground="#ffffff",
            relief="flat", bd=0, padx=12, pady=6, cursor="hand2", command=self.quit_application
        )
        btn_quit.pack(side="right", fill="x", expand=True, padx=(5, 0))

    def start_key_recording(self):
        """Puts the app into key listening mode to capture the next physical keypress."""
        with self.lock:
            self.is_recording_key = True
        self.btn_pick_key.config(text="Press Any Key...", bg="#e67e22", fg="#ffffff")
        self.key_badge.config(text="...", fg="#f39c12", bg="#2c3e50")
        logging.info("Listening for next keypress to bind as autorun key...")

    def set_autorun_key(self, new_key):
        """Thread-safely sets the active autorun key and updates all UI elements."""
        with self.lock:
            if self.autorun_active:
                self.stop_autorun(reason="Key changed while active")
            self.autorun_key = new_key
            self.is_recording_key = False
            self.key_press_timestamps.clear()
            key_name = self.get_key_display_name(new_key)
            logging.info(f"Autorun key set to: {key_name} ({repr(new_key)})")
            
        self.post_ui(self.update_key_ui)

    def update_key_ui(self):
        """Updates GUI labels to reflect the current autorun key."""
        key_name = self.get_key_display_name()
        self.current_key_display_var.set(key_name)
        self.key_badge.config(text=key_name, fg="#3498db", bg="#2c3e50")
        self.btn_pick_key.config(text="Pick Any Key", bg="#2c3e50", fg="#ffffff")
        self.preset_var.set(next((name for name, key in KEY_PRESETS.items() if key == self.autorun_key), 'Select preset...'))
        self.save_settings()

    def on_preset_selected(self, event=None):
        """Callback when user picks a preset from the combobox."""
        selected_name = self.preset_var.get()
        if selected_name in KEY_PRESETS:
            key_val = KEY_PRESETS[selected_name]
            self.set_autorun_key(key_val)

    def on_activation_mode_changed(self, event=None):
        with self.lock:
            self.activation_mode = self.activation_mode_var.get()
            self.keyboard_shortcuts_enabled = self.activation_mode in ('Triple W', 'Both')
            self.autorun_mouse_buttons = (MOUSE_TOGGLE_PRESETS[self.selected_mouse_toggle]
                                         if self.activation_mode in ('MouseClick', 'Both') else ())
            self.key_press_timestamps.clear()
            if self.activation_mode == 'None':
                self.stop_autorun(reason='Autorun shortcuts disabled')

    def on_timeout_changed(self, val):
        """Callback when timeout slider is dragged."""
        with self.lock:
            self.autorun_timeout = float(val)
            logging.info(f"Configuration changed: Auto-stop timeout set to {self.autorun_timeout} seconds")

    def hide_window(self):
        """Withdraws (hides) the window to run silently in the system tray."""
        logging.info("Hiding configuration panel (minimizing to tray).")
        self.root.withdraw()

    def show_window(self, icon=None, item=None):
        """Thread-safely restores and focuses the Tkinter GUI window."""
        logging.info("Restoring configuration panel from system tray.")
        self.post_ui(self._restore_window)

    def _restore_window(self):
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()

    def quit_application(self, icon=None, item=None):
        """Terminates listener, background worker, system tray, and Tkinter for a clean exit."""
        logging.info("Terminating application...")
        with self.lock:
            self.running = False
            self.stop_all(reason="Application shutdown")
        
        # Wake up hold worker to let it terminate cleanly
        self.hold_worker_event.set()
        
        # Stop keyboard hook listener
        if self.listener:
            try:
                self.listener.stop()
            except Exception as e:
                logging.error(f"Error stopping listener: {e}")
        if self.mouse_listener:
            self.mouse_listener.stop()
            
        # Stop system tray icon safely
        if self.icon:
            try:
                self.icon.stop()
            except Exception as e:
                logging.error(f"Error stopping system tray icon: {e}")
            
        # Destroy Tkinter root window
        self.post_ui(self.root.destroy)

    def update_gui_loop(self):
        """Periodic loop running on the Tkinter main thread to refresh the monitor panel."""
        while True:
            try:
                callback = self.ui_tasks.get_nowait()
            except queue.Empty:
                break
            try:
                callback()
            except Exception:
                logging.exception("UI update failed")
        if not self.running:
            return
            
        with self.lock:
            is_active = self.autorun_active
            end_time = self.stop_timer_end_time
            current_key_name = self.get_key_display_name()
            mouse_active = self.mouse_hold_active
            mouse_end = self.mouse_hold_end_time
            mouse_enabled = self.mouse_hold_enabled
            keyboard_enabled = self.keyboard_shortcuts_enabled
            mouse_toggle_enabled = bool(self.autorun_mouse_buttons)
            
        if is_active:
            self.status_var.set("ACTIVE")
            self.status_disp.config(fg="#2ecc71")
            remaining = max(0.0, end_time - time.monotonic())
            self.timer_var.set(f"{remaining:.1f}s remaining [{current_key_name}]")
            self.timer_disp.config(fg="#2ecc71")
        else:
            self.status_var.set("IDLE")
            self.status_disp.config(fg="#95a5a6")
            if keyboard_enabled:
                self.timer_var.set(f"Standby (Tap {current_key_name} {self.presses_required}x to trigger)")
            elif mouse_toggle_enabled:
                self.timer_var.set("Standby (Mouse toggle only)")
            else:
                self.timer_var.set("Autorun shortcuts disabled" if self.activation_mode == 'None'
                                   else "Select a mouse button to enable autorun")
            self.timer_disp.config(fg="#7f8c8d")
            
        if mouse_active:
            self.mouse_status_var.set(f"Left mouse: HOLDING ({max(0, mouse_end - time.monotonic()):.0f}s) - click to release")
        else:
            self.mouse_status_var.set("Left mouse: ready (triple-click to hold)" if mouse_enabled else "Left mouse hold: disabled")
        if self.icon:
            active = is_active or mouse_active
            if getattr(self, '_tray_active', None) != active:
                self.icon.icon = self.create_status_icon(active)
                self._tray_active = active
        self.root.after(50, self.update_gui_loop)

    def start_autorun(self):
        """Activate autorun with a deadline checked by the input worker."""
        with self.lock:
            if self.autorun_active or not self.running:
                return
            
            key_name = self.get_key_display_name()
            logging.info(f"=== ACTIVATING AUTORUN (Holding '{key_name}') ===")
            self.autorun_active = True
            self.key_press_timestamps.clear()
            self.stop_timer_end_time = time.monotonic() + self.autorun_timeout
            
            # Trigger custom floating overlay toast
            self.show_overlay_toast(f"AutoRun ({key_name}): ACTIVE", "#2ecc71")
            
            # Wake up persistent key-hold worker thread
            self.hold_worker_event.set()

    def _persistent_key_hold_worker(self):
        """Process physical inputs away from Windows hooks; serialize all hold I/O."""
        while self.running:
            self.hold_worker_event.wait(0.05)
            self.hold_worker_event.clear()
            try:
                while self.running:
                    try:
                        callback, args = self.input_events.get_nowait()
                    except queue.Empty:
                        break
                    callback(*args)
                self._hold_tick()
            except Exception:
                logging.exception("Input worker error; releasing holds")
                self.stop_all(reason="Input error")

    def enqueue_input(self, callback, *args):
        self.input_events.put((callback, args))
        self.hold_worker_event.set()

    def _hold_tick(self):
        with self.lock:
            if not self.running:
                return
            now = time.monotonic()
            if self.autorun_active:
                if now >= self.stop_timer_end_time:
                    self.stop_autorun(reason="Auto-stop timeout")
                else:
                    if self.hold_shift_enabled and not self.matches_key(self.autorun_key, keyboard.Key.shift):
                        self.keyboard_controller.press(keyboard.Key.shift)
                        self.shift_held = True
                    self.keyboard_controller.press(self.autorun_key)
            if self.mouse_hold_active:
                if now >= self.mouse_hold_end_time:
                    self.stop_mouse_hold(reason="Auto-stop timeout")
                elif self.mouse_hold_pending:
                    self.mouse_controller.press(mouse.Button.left)
                    self.mouse_hold_pending = False

    def stop_autorun(self, reason="User manual cancel"):
        """Release immediately under the same lock used for key presses."""
        with self.lock:
            if not self.autorun_active:
                return
            
            key_name = self.get_key_display_name()
            logging.info(f"=== STOPPING AUTORUN ({reason}) ===")
            self.autorun_active = False
            self.stop_timer_end_time = 0.0
            self.key_press_timestamps.clear()
            try:
                self.keyboard_controller.release(self.autorun_key)
            except Exception:
                logging.exception("Failed to release autorun key")
            self._release_shift()
            
            # Trigger custom floating overlay toast
            self.show_overlay_toast(f"AutoRun ({key_name}): STOPPED", "#e74c3c")

    def _release_shift(self):
        """Release only the extra modifier owned by AutoRunner."""
        if self.shift_held:
            try:
                self.keyboard_controller.release(keyboard.Key.shift)
            except Exception:
                logging.exception("Failed to release Shift")
            else:
                self.shift_held = False

    def on_hold_shift_changed(self):
        with self.lock:
            self.hold_shift_enabled = self.hold_shift_var.get()
            if not self.hold_shift_enabled:
                self._release_shift()
            self.hold_worker_event.set()

    def on_mouse_enabled_changed(self):
        with self.lock:
            self.mouse_hold_enabled = self.mouse_enabled_var.get()
            self.mouse_click_timestamps.clear()
            if not self.mouse_hold_enabled:
                self.stop_mouse_hold(reason="Disabled in settings")

    def on_mouse_toggle_changed(self, event=None):
        with self.lock:
            self.selected_mouse_toggle = self.mouse_toggle_var.get()
            self.autorun_mouse_buttons = (MOUSE_TOGGLE_PRESETS[self.selected_mouse_toggle]
                                         if self.activation_mode in ('MouseClick', 'Both') else ())

    def on_click(self, x, y, button, pressed):
        if button in (mouse.Button.x1, mouse.Button.x2):
            with self.lock:
                if not self.running:
                    return
                if not pressed:
                    self.side_buttons_down.discard(button)
                elif button not in self.side_buttons_down:
                    self.side_buttons_down.add(button)
                    if button in self.autorun_mouse_buttons and not self.is_recording_key:
                        if self.autorun_active:
                            self.stop_autorun(reason="Mouse side button toggle")
                        else:
                            self.start_autorun()
            return
        if button != mouse.Button.left:
            return
        with self.lock:
            if not self.running:
                return
            if pressed:
                if self.left_button_down:
                    return
                self.left_button_down = True
                if self.mouse_hold_active:
                    self.stop_mouse_hold(reason="Physical left click")
                    return
                if self.mouse_hold_enabled:
                    now = time.monotonic()
                    self.mouse_click_timestamps = [t for t in self.mouse_click_timestamps if now - t <= 1.0]
                    self.mouse_click_timestamps.append(now)
            else:
                if not self.left_button_down:
                    return
                self.left_button_down = False
                if self.mouse_hold_enabled and len(self.mouse_click_timestamps) >= 3:
                    # Hold only after the third release so it cannot undo the hold.
                    if time.monotonic() - self.mouse_click_timestamps[-3] <= 1.0:
                        self.mouse_hold_active = True
                        self.mouse_hold_pending = True
                        self.mouse_hold_end_time = time.monotonic() + self.autorun_timeout
                        self.hold_worker_event.set()
                        self.show_overlay_toast("Left mouse: HOLDING", "#2ecc71")
                    self.mouse_click_timestamps.clear()

    def stop_mouse_hold(self, reason="User manual cancel"):
        with self.lock:
            self.mouse_click_timestamps.clear()
            if not self.mouse_hold_active:
                return
            self.mouse_hold_active = False
            self.mouse_hold_pending = False
            self.mouse_hold_end_time = 0.0
            try:
                self.mouse_controller.release(mouse.Button.left)
            except Exception:
                logging.exception("Failed to release left mouse button")
            logging.info("Mouse hold stopped: %s", reason)
            self.show_overlay_toast("Left mouse: RELEASED", "#e74c3c")

    def stop_all(self, reason="Release all"):
        with self.lock:
            self.stop_autorun(reason)
            self.stop_mouse_hold(reason)
            self.key_press_timestamps.clear()

    def win32_mouse_event_filter(self, msg, data):
        return not (getattr(data, 'flags', 0) & 0x03)

    def win32_event_filter(self, msg, data):
        """
        Intercepts low-level keyboard messages on Windows.
        Returns False for injected events so our hook listener ignores them.
        """
        try:
            flags = getattr(data, 'flags', 0)
            if flags & 0x10:
                return False
        except Exception:
            return True
        return True

    def on_press(self, key):
        """Handles physical keyboard press events."""
        c_key = self.get_canonical_key(key)
        if c_key is None:
            return

        with self.lock:
            if not self.running:
                return
            is_repeat = c_key in self.physically_down_keys
            self.physically_down_keys.add(c_key)
            if self.matches_key(key, keyboard.Key.esc):
                self.stop_all(reason="Escape")
            
            # 1. Key Recording Mode
            if self.is_recording_key:
                if not is_repeat:
                    if key == keyboard.Key.esc:
                        logging.info("Key recording cancelled by Escape.")
                        self.is_recording_key = False
                        self.post_ui(self.update_key_ui)
                    else:
                        if hasattr(key, 'char') and key.char is not None:
                            new_key = key.char.lower()
                        else:
                            new_key = key
                        if self.autorun_active:
                            self.stop_autorun(reason="Key changed while active")
                        self.autorun_key = new_key
                        self.is_recording_key = False
                        self.key_press_timestamps.clear()
                        key_name = self.get_key_display_name(new_key)
                        logging.info(f"Autorun key set to: {key_name} ({repr(new_key)})")
                        self.post_ui(self.update_key_ui)
                return

            # Mouse-only mode ignores keyboard toggles/cancels; Escape above
            # still releases all holds, and key recording remains available.
            if not self.keyboard_shortcuts_enabled:
                return

            # 2. Check if we need to STOP active autorun
            if self.autorun_active:
                # Only a fresh physical press cancels, never held-key repeats.
                if is_repeat:
                    return

                # Interruption keys: configured key itself, WASD, arrow keys, space, esc
                is_cancel_key = (
                    self.matches_key(key, self.autorun_key) or
                    self.matches_key(key, 'w') or
                    self.matches_key(key, 'a') or
                    self.matches_key(key, 's') or
                    self.matches_key(key, 'd') or
                    self.matches_key(key, keyboard.Key.up) or
                    self.matches_key(key, keyboard.Key.down) or
                    self.matches_key(key, keyboard.Key.left) or
                    self.matches_key(key, keyboard.Key.right) or
                    self.matches_key(key, keyboard.Key.space) or
                    self.matches_key(key, keyboard.Key.esc)
                )
                if is_cancel_key:
                    key_name = self.get_key_display_name(key)
                    logging.info(f"Physical cancel key press detected: '{key_name}' while ACTIVE.")
                    self.stop_autorun(reason=f"Physical press '{key_name}'")
                    return

            # 3. Check if we need to ACTIVATE autorun
            if not is_repeat and self.matches_key(key, self.autorun_key):
                now = time.monotonic()
                self.key_press_timestamps.append(now)
                required = self.presses_required
                if len(self.key_press_timestamps) > required:
                    self.key_press_timestamps.pop(0)
                
                if len(self.key_press_timestamps) == required:
                    elapsed = self.key_press_timestamps[-1] - self.key_press_timestamps[0]
                    allowed_time = (required - 1) * 0.50
                    if elapsed <= allowed_time:
                        key_name = self.get_key_display_name()
                        logging.info(f"{required}-tap '{key_name}' detected! (Elapsed: {elapsed:.2f}s)")
                        self.key_press_timestamps.clear()
                        self.start_autorun()

    def on_release(self, key):
        """Handles physical keyboard release events to track physical key states."""
        c_key = self.get_canonical_key(key)
        if c_key is None:
            return
        with self.lock:
            self.physically_down_keys.discard(c_key)

    def run(self):
        """Starts the keyhook listener, launches the system tray in a background thread, and runs Tkinter."""
        logging.info("Starting AutoRunner Listener...")
        self.listener = keyboard.Listener(
            on_press=lambda key: self.enqueue_input(self.on_press, key),
            on_release=lambda key: self.enqueue_input(self.on_release, key),
            win32_event_filter=self.win32_event_filter
        )
        self.listener.daemon = True
        self.listener.start()
        logging.info("Keyboard listener thread started.")
        self.mouse_listener = mouse.Listener(
            on_click=lambda x, y, button, pressed: self.enqueue_input(self.on_click, x, y, button, pressed),
            win32_event_filter=self.win32_mouse_event_filter,
        )
        self.mouse_listener.daemon = True
        self.mouse_listener.start()

        # System tray menu setup
        menu = pystray.Menu(
            pystray.MenuItem("Open Settings GUI", self.show_window, default=True),
            pystray.MenuItem("Toggle Autorun", lambda icon, item: self.stop_autorun() if self.autorun_active else self.start_autorun()),
            pystray.MenuItem("Release All Holds", lambda icon, item: self.stop_all()),
            pystray.MenuItem("Exit Application", self.quit_application)
        )

        self.icon = pystray.Icon(
            "autorunner",
            icon=self.app_icon_image,
            title="AutoRunner",
            menu=menu
        )
        
        # Start System Tray loop on a background thread so Tkinter can occupy the main thread
        tray_thread = threading.Thread(target=self.icon.run, name="TrayIconThread", daemon=True)
        tray_thread.start()
        logging.info("System Tray background thread started.")
        
        # Start Tkinter main loop (blocking main thread)
        logging.info("Starting Tkinter GUI event loop on main thread...")
        self.root.mainloop()
        logging.info("Tkinter GUI event loop ended. Exiting.")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="AutoRunner with Settings, HUD Toast Overlay & Custom Key Selection")
    parser.add_argument(
        "--timeout", 
        type=float, 
        default=300.0, 
        help="Timeout in seconds to automatically stop autorunning (default: 300)"
    )
    parser.add_argument(
        "--key",
        type=str,
        default="w",
        help="Default key to simulate and trigger autorun (default: 'w')"
    )
    args = parser.parse_args()

    instance = SingleInstance()
    if not instance.acquire():
        logging.info('AutoRunner is already running; restoring its settings panel.')
        restore_existing_window()
        sys.exit(0)
    app = None
    try:
        logging.info(f"Initializing AutoRunner GUI with default timeout of {args.timeout}s and key '{args.key}'.")
        app = AutoRunnerApp(default_timeout=args.timeout, default_key=args.key)
        app.run()
    finally:
        if app is not None and app.running:
            app.quit_application()
            app.hold_thread.join(1)
        instance.close()
