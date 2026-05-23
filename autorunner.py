import os
import sys
import subprocess

# Self-healing dependency check and auto-installer
try:
    from PIL import Image, ImageDraw
    import pystray
    from pynput import keyboard
except ImportError:
    print("[AutoRunner] Missing dependencies globally. Installing via pip...")
    try:
        # Programmatically run pip to install required libraries globally
        subprocess.check_call([sys.executable, "-m", "pip", "install", "pynput", "pystray", "Pillow"])
        print("[AutoRunner] Dependencies installed successfully! Booting application...")
        # Re-import after successful installation
        from PIL import Image, ImageDraw
        import pystray
        from pynput import keyboard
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
import tkinter as tk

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
# Set to True to open the Settings Panel immediately on launch.
# Set to False to boot silently in the system tray.
SHOW_GUI_ON_STARTUP = True

class AutoRunnerApp:
    def __init__(self, default_timeout=300.0, default_presses=3):
        self.lock = threading.Lock()
        self.running = True
        
        # State variables
        self.autorun_active = False
        self.w_press_timestamps = []
        self.stop_timer = None
        self.stop_timer_end_time = 0.0
        
        # Adjustable Configurations (synced with GUI)
        self.autorun_timeout = default_timeout
        self.w_presses_required = default_presses
        
        # IO Controllers
        self.keyboard_controller = keyboard.Controller()
        self.listener = None
        self.icon = None
        
        # Generate custom PIL images for system tray
        logging.info("Generating system tray icons...")
        self.idle_image = self.create_status_icon(active=False)
        self.active_image = self.create_status_icon(active=True)
        
        # Tkinter UI Main Window Setup
        self.root = tk.Tk()
        self.root.title("AutoRunner Panel")
        self.root.geometry("380x520")
        self.root.resizable(False, False)
        self.root.configure(bg="#121212")  # Deep black/charcoal
        
        # Intercept window close button (X) to hide to tray instead of exiting
        self.root.protocol("WM_DELETE_WINDOW", self.hide_window)
        
        # GUI variables
        self.status_var = tk.StringVar(value="IDLE")
        self.timer_var = tk.StringVar(value="Not running")
        self.presses_var = tk.IntVar(value=self.w_presses_required)
        self.timeout_var = tk.IntVar(value=int(self.autorun_timeout))
        self.show_overlay_var = tk.BooleanVar(value=True)  # Overlay toggle (on by default)
        
        # Build layout
        self.build_gui()
        
        # Control window startup visibility based on SHOW_GUI_ON_STARTUP boolean config
        if not SHOW_GUI_ON_STARTUP:
            self.root.withdraw()
            logging.info("Starting minimized to system tray (hidden panel).")
        else:
            logging.info("Starting with Settings Panel visible.")
        
        # Start periodic GUI updater loop
        self.update_gui_loop()

    def create_status_icon(self, active=False):
        """Generates a high-quality 64x64 RGBA status icon dynamically using Pillow."""
        width, height = 64, 64
        image = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        draw = ImageDraw.Draw(image)
        
        if active:
            # Active glowing green
            draw.ellipse([2, 2, 62, 62], fill=(46, 204, 113, 30), outline=(46, 204, 113, 100), width=1)
            draw.ellipse([6, 6, 58, 58], fill=(39, 174, 96, 255), outline=(46, 204, 113, 255), width=3)
            color_w = (255, 255, 255, 255)
            draw.ellipse([46, 44, 52, 50], fill=(255, 255, 255, 255), outline=(46, 204, 113, 255), width=1)
        else:
            # Idle slate gray
            draw.ellipse([2, 2, 62, 62], fill=(52, 73, 94, 20), outline=(52, 73, 94, 80), width=1)
            draw.ellipse([6, 6, 58, 58], fill=(44, 62, 80, 255), outline=(127, 140, 141, 255), width=3)
            color_w = (189, 195, 199, 255)
            draw.ellipse([46, 44, 52, 50], fill=(127, 140, 141, 255), outline=(127, 140, 141, 255), width=1)
            
        # Stylized modern W
        draw.line([(18, 22), (25, 42), (32, 28), (39, 42), (46, 22)], fill=color_w, width=4, joint="round")
        return image

    def build_gui(self):
        """Constructs a premium, modern dark-themed GUI layout using basic Tkinter elements."""
        
        # 1. Main Header
        header_frame = tk.Frame(self.root, bg="#121212", pady=12)
        header_frame.pack(fill="x")
        
        title_label = tk.Label(
            header_frame, text="AUTORUNNER", font=("Segoe UI", 18, "bold"),
            fg="#ffffff", bg="#121212"
        )
        title_label.pack()
        
        subtitle_label = tk.Label(
            header_frame, text="Global Autorun Settings & Monitor", font=("Segoe UI", 9),
            fg="#7f8c8d", bg="#121212"
        )
        subtitle_label.pack()
        
        # Divider line
        divider = tk.Frame(self.root, height=1, bg="#2c3e50")
        divider.pack(fill="x", padx=20)
        
        # 2. Monitor Panel (Status, Countdown)
        monitor_frame = tk.Frame(self.root, bg="#1e1e1e", bd=1, relief="solid", highlightbackground="#2c3e50")
        monitor_frame.pack(fill="x", padx=20, pady=12)
        
        status_label_title = tk.Label(
            monitor_frame, text="SYSTEM STATUS", font=("Segoe UI", 8, "bold"),
            fg="#95a5a6", bg="#1e1e1e"
        )
        status_label_title.pack(anchor="w", padx=15, pady=(8, 2))
        
        self.status_disp = tk.Label(
            monitor_frame, textvariable=self.status_var, font=("Segoe UI", 24, "bold"),
            fg="#95a5a6", bg="#1e1e1e"
        )
        self.status_disp.pack(anchor="w", padx=15)
        
        timer_label_title = tk.Label(
            monitor_frame, text="AUTO-STOP COUNTDOWN", font=("Segoe UI", 8, "bold"),
            fg="#95a5a6", bg="#1e1e1e"
        )
        timer_label_title.pack(anchor="w", padx=15, pady=(8, 2))
        
        self.timer_disp = tk.Label(
            monitor_frame, textvariable=self.timer_var, font=("Segoe UI", 12, "bold"),
            fg="#ecf0f1", bg="#1e1e1e"
        )
        self.timer_disp.pack(anchor="w", padx=15, pady=(0, 12))

        # 3. Settings Control Panel
        controls_frame = tk.Frame(self.root, bg="#121212")
        controls_frame.pack(fill="both", expand=True, padx=20)
        
        # Slide 1: Presses Count (2-5)
        lbl_presses_title = tk.Label(
            controls_frame, text="W Presses Required to Activate (2 - 5):", 
            font=("Segoe UI", 9, "bold"), fg="#ffffff", bg="#121212"
        )
        lbl_presses_title.pack(anchor="w", pady=(5, 2))
        
        self.scale_presses = tk.Scale(
            controls_frame, from_=2, to=5, orient="horizontal", 
            variable=self.presses_var, bg="#1e1e1e", fg="#ffffff", 
            highlightthickness=0, troughcolor="#2c3e50", activebackground="#3498db",
            command=self.on_presses_changed
        )
        self.scale_presses.pack(fill="x")

        # Slide 2: Timeout Value (10s - 600s)
        lbl_timeout_title = tk.Label(
            controls_frame, text="Auto-Stop Timeout Duration (Seconds):", 
            font=("Segoe UI", 9, "bold"), fg="#ffffff", bg="#121212"
        )
        lbl_timeout_title.pack(anchor="w", pady=(10, 2))
        
        self.scale_timeout = tk.Scale(
            controls_frame, from_=10, to=600, orient="horizontal", resolution=10,
            variable=self.timeout_var, bg="#1e1e1e", fg="#ffffff",
            highlightthickness=0, troughcolor="#2c3e50", activebackground="#3498db",
            command=self.on_timeout_changed
        )
        self.scale_timeout.pack(fill="x")
        
        # Overlay Toggle Checkbox
        self.chk_overlay = tk.Checkbutton(
            controls_frame, text="Enable Screen Overlay Toast (Shows over Games/Apps)", 
            variable=self.show_overlay_var, font=("Segoe UI", 9),
            bg="#121212", fg="#ffffff", selectcolor="#1e1e1e",
            activebackground="#121212", activeforeground="#ffffff",
            highlightthickness=0, bd=0
        )
        self.chk_overlay.pack(anchor="w", pady=(12, 5))
        
        # 4. Action Buttons Footer
        footer_frame = tk.Frame(self.root, bg="#121212")
        footer_frame.pack(fill="x", side="bottom", padx=20, pady=12)
        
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

    def on_presses_changed(self, val):
        """Callback when trigger presses slider is dragged."""
        with self.lock:
            self.w_presses_required = int(val)
            self.w_press_timestamps.clear()  # Clear queue to prevent stale timings from old slider settings
            logging.info(f"Configuration changed: Presses to activate set to {self.w_presses_required}")

    def on_timeout_changed(self, val):
        """Callback when timeout slider is dragged."""
        with self.lock:
            self.autorun_timeout = float(val)
            logging.info(f"Configuration changed: Auto-stop timeout set to {self.autorun_timeout} seconds")

    def show_overlay_toast(self, text, color):
        """Thread-safely schedules a high-priority overlay toast on the Tkinter main thread."""
        if not self.show_overlay_var.get():
            return
        self.root.after(0, lambda: self._create_overlay_toast(text, color))

    def _create_overlay_toast(self, text, color):
        """Spawns a highly styled, frameless, semi-transparent, always-on-top HUD overlay toast."""
        try:
            toast = tk.Toplevel(self.root)
            toast.overrideredirect(True)  # Frameless window
            toast.attributes("-topmost", True)  # Always on top
            toast.attributes("-alpha", 0.85)  # Glass-like transparency
            toast.configure(bg="#121212")
            
            # Position calculations: bottom-right of the primary display (hovering above taskbar)
            screen_width = self.root.winfo_screenwidth()
            screen_height = self.root.winfo_screenheight()
            width = 240
            height = 46
            x = screen_width - width - 30
            y = screen_height - height - 80  # Keeps it floating above the taskbar
            toast.geometry(f"{width}x{height}+{x}+{y}")
            
            # Glowing border container frame
            border_frame = tk.Frame(toast, bg=color, bd=2)
            border_frame.pack(fill="both", expand=True)
            
            # Inner container frame
            content_frame = tk.Frame(border_frame, bg="#121212")
            content_frame.pack(fill="both", expand=True, padx=2, pady=2)
            
            # Alert Text Label
            label = tk.Label(
                content_frame, text=text, font=("Segoe UI", 11, "bold"),
                fg="#ffffff", bg="#121212"
            )
            label.pack(fill="both", expand=True)
            
            # Automatically destroy toast after 1.5 seconds (1500 ms)
            toast.after(1500, toast.destroy)
        except Exception as e:
            logging.error(f"Failed to render overlay toast notification: {e}")

    def hide_window(self):
        """Withdraws (hides) the window to run silently in the system tray."""
        logging.info("Hiding configuration panel (minimizing to tray).")
        self.root.withdraw()

    def show_window(self, icon=None, item=None):
        """Thread-safely restores and focuses the Tkinter GUI window."""
        logging.info("Restoring configuration panel from system tray.")
        self.root.after(0, self._restore_window)

    def _restore_window(self):
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()

    def quit_application(self, icon=None, item=None):
        """Terminates the keyhook, system tray loop, and Tkinter main loop for a clean exit."""
        logging.info("Terminating application...")
        self.running = False
        
        # Stop autorun first (releases key)
        self.stop_autorun(reason="Application shutdown")
        
        # Stop keyboard hook listener
        if self.listener:
            self.listener.stop()
            
        # Stop system tray icon
        if self.icon:
            self.icon.stop()
            
        # Destroy Tkinter root window
        self.root.after(0, self.root.destroy)

    def update_gui_loop(self):
        """Periodic loop running on the Tkinter main thread to refresh the monitor panel."""
        if not self.running:
            return
            
        with self.lock:
            is_active = self.autorun_active
            end_time = self.stop_timer_end_time
            
        # Update labels and colors safely on main GUI thread
        if is_active:
            self.status_var.set("ACTIVE")
            self.status_disp.config(fg="#2ecc71")  # Emerald green
            
            # Calculate remaining time
            remaining = max(0.0, end_time - time.time())
            self.timer_var.set(f"{remaining:.1f} seconds remaining")
            self.timer_disp.config(fg="#2ecc71")
        else:
            self.status_var.set("IDLE")
            self.status_disp.config(fg="#95a5a6")  # Slate gray
            self.timer_var.set("Standby (Press W to trigger)")
            self.timer_disp.config(fg="#7f8c8d")
            
        # Re-schedule update in 100ms
        self.root.after(100, self.update_gui_loop)

    def start_autorun(self):
        """Activates autorun: holds down 'W' and starts the auto-stop timer."""
        with self.lock:
            if self.autorun_active:
                return
            
            logging.info("=== ACTIVATING AUTORUN ===")
            self.autorun_active = True
            self.stop_timer_end_time = time.time() + self.autorun_timeout
            
            # Start timer for auto-stop
            if self.stop_timer:
                self.stop_timer.cancel()
            self.stop_timer = threading.Timer(self.autorun_timeout, self._on_timeout_stop)
            self.stop_timer.daemon = True
            self.stop_timer.start()
            logging.info(f"Auto-stop timer scheduled for {self.autorun_timeout} seconds.")
            
            # Trigger custom floating overlay toast
            self.show_overlay_toast("🏃‍♂️ AutoRun: ACTIVE", "#2ecc71")
            
            # Update tray icon
            if self.icon:
                self.icon.icon = self.active_image
                self.icon.title = f"AutoRunner: ACTIVE (stops in {int(self.autorun_timeout)}s)"
            
            # Spawn a background thread to repeatedly send keydown signals
            threading.Thread(target=self._keep_pressing_w, name="KeyRepeatThread", daemon=True).start()

    def _keep_pressing_w(self):
        """Repeatedly sends the W keydown message to simulate a physical key hold for all Windows apps."""
        logging.info("KeyRepeatThread started.")
        while True:
            with self.lock:
                if not self.autorun_active:
                    break
            try:
                self.keyboard_controller.press('w')
            except Exception as e:
                logging.error(f"Error in KeyRepeatThread: {e}")
            time.sleep(0.05)  # Repeat every 50ms (simulates standard repeat rate)
        
        # When loop terminates, guarantee key release
        try:
            self.keyboard_controller.release('w')
            logging.info("KeyRepeatThread ended. Key released.")
        except Exception as e:
            logging.error(f"Failed to release W key in KeyRepeatThread: {e}")

    def stop_autorun(self, reason="User manual cancel"):
        """Deactivates autorun: releases 'W' and cancels the timer."""
        with self.lock:
            if not self.autorun_active:
                return
            
            logging.info(f"=== STOPPING AUTORUN ({reason}) ===")
            self.autorun_active = False
            self.stop_timer_end_time = 0.0
            
            # Cancel timer
            if self.stop_timer:
                self.stop_timer.cancel()
                self.stop_timer = None
                logging.info("Auto-stop timer cancelled.")
                
            # Trigger custom floating overlay toast
            self.show_overlay_toast("🛑 AutoRun: STOPPED", "#e74c3c")
            
            # Update tray icon
            if self.icon:
                self.icon.icon = self.idle_image
                self.icon.title = "AutoRunner: Idle"
                
            # Release 'W' key instantly
            try:
                self.keyboard_controller.release('w')
                logging.info("Simulated releasing 'W' key.")
            except Exception as e:
                logging.error(f"Failed to release 'W' key: {e}")

    def _on_timeout_stop(self):
        """Called by the timer thread when the autorun timeout is reached."""
        logging.info("Auto-stop timer elapsed.")
        self.stop_autorun(reason=f"Reached {self.autorun_timeout}s timeout limit")

    def win32_event_filter(self, msg, data):
        """
        Intercepts low-level keyboard messages on Windows.
        Returns False for injected events so our hook listener ignores them,
        preventing simulated keypresses from stopping autorun or double-triggering.
        """
        try:
            flags = getattr(data, 'flags', 0)
            if flags & 0x10:
                # Simulated keypress (injected flag set) - tell pynput's listener to ignore it
                return False
        except Exception as e:
            logging.error(f"Error reading win32 event filter: {e}")
        return True

    def on_press(self, key):
        """Handles physical keyboard press events."""
        # Key comparison
        key_char = None
        if hasattr(key, 'char') and key.char is not None:
            key_char = key.char.lower()
            
        # 1. Check if we need to STOP active autorun
        if self.autorun_active:
            if key_char in ['a', 's', 'd', 'w']:
                logging.info(f"Physical key press detected: '{key_char}' while ACTIVE.")
                threading.Thread(target=self.stop_autorun, args=(f"Physical press '{key_char}'",), daemon=True).start()
                return

        # 2. Check if we need to ACTIVATE autorun
        if key_char == 'w':
            now = time.time()
            with self.lock:
                self.w_press_timestamps.append(now)
                # Keep only the last N timestamps where N is dynamic presses count
                required = self.w_presses_required
                if len(self.w_press_timestamps) > required:
                    self.w_press_timestamps.pop(0)
                
                # Check if we have dynamic trigger count and within time limit
                if len(self.w_press_timestamps) == required:
                    elapsed = self.w_press_timestamps[-1] - self.w_press_timestamps[0]
                    # Allowed interval escalates slightly with more presses (0.50s per press interval)
                    allowed_time = (required - 1) * 0.50
                    if elapsed <= allowed_time:
                        logging.info(f"{required}-press 'W' detected! (Elapsed: {elapsed:.2f}s)")
                        self.w_press_timestamps.clear()  # Clear to avoid double trigger
                        threading.Thread(target=self.start_autorun, daemon=True).start()

    def run(self):
        """Starts the keyhook listener, launches the system tray in a background thread, and runs Tkinter."""
        logging.info("Starting AutoRunner Listener...")
        self.listener = keyboard.Listener(
            on_press=self.on_press,
            win32_event_filter=self.win32_event_filter
        )
        self.listener.daemon = True
        self.listener.start()
        logging.info("Keyboard listener thread started.")

        # System tray menu setup
        menu = pystray.Menu(
            pystray.MenuItem("Open Settings GUI", self.show_window, default=True),
            pystray.MenuItem("Toggle Autorun", lambda icon, item: self.stop_autorun() if self.autorun_active else self.start_autorun()),
            pystray.MenuItem("Exit Application", self.quit_application)
        )

        self.icon = pystray.Icon(
            "autorunner",
            icon=self.idle_image,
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
    parser = argparse.ArgumentParser(description="AutoRunner with Settings & HUD Toast Overlay")
    parser.add_argument(
        "--timeout", 
        type=float, 
        default=300.0, 
        help="Timeout in seconds to automatically stop autorunning (default: 300)"
    )
    parser.add_argument(
        "--presses", 
        type=int, 
        default=3, 
        help="Required physical 'w' presses to activate (default: 3)"
    )
    args = parser.parse_args()

    logging.info(f"Initializing AutoRunner GUI with default timeout of {args.timeout}s and trigger count of {args.presses}.")
    app = AutoRunnerApp(default_timeout=args.timeout, default_presses=args.presses)
    app.run()
