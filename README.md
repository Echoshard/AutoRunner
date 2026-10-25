# AutoRunner

A Windows accessibility helper that holds a movement key or the left mouse button so you can rest your hands. Runs in the system tray with a settings panel and optional status overlays.

## Use

1. Open `autorunner.exe` and minimize the settings panel to the tray.
2. **Autorun:** tap `W` three times quickly, then let go. Tap `W` again, or press `A`, `S`, `D`, an arrow key, or Space to stop. You can choose a different autorun key and 2–5 activation taps in settings.
   **Mouse shortcut:** a single click of **mouse button 4 or 5** (the side/back and forward buttons) also toggles autorun on/off. Both work by default; choose Mouse 4 only, Mouse 5 only, or Disabled in **Single-click autorun toggle**. This holds your configured movement key and shows the same green ACTIVE / red STOPPED toasts. The side-button clicks still reach the game/application.
   **Mouse only:** uncheck **Keyboard shortcuts (uncheck for mouse only)** to disable keyboard activation and cancellation. Mouse 4/5 still toggles the configured held key, and Escape still releases all holds.
   **Sprint:** check **Hold Shift with autorun (sprint)** to hold Shift alongside your selected key. You can change this while autorun is active; unchecking releases the extra Shift immediately. Stopping autorun also releases Shift.
3. **Mouse hold:** click the left mouse button three times within one second, then let go. AutoRunner holds the button after the third release. Click once more to release it. This is a continuous hold, not repeated clicking.
4. **Release both:** press **Escape**, click **Release All Holds**, or choose **Release All Holds** from the tray menu. Quitting also releases both.

Keyboard and mouse holds work independently and can run together. Both stop automatically after the configured timeout (300 seconds by default). Changing the timeout applies to the next activation. Uncheck the mouse option to disable triple-click activation and release any active mouse hold.

The mouse shortcut is global, so triple-clicking in other applications also activates it while enabled. The original clicks still reach the foreground application. The tray icon turns green while either hold is active; the panel shows each hold's status and remaining time.

Some games restrict simulated input. If a game runs as administrator, AutoRunner may need the same privilege level. Overlays are intended for windowed or borderless games; exclusive fullscreen games may hide them.

## Run from source

Use `run.bat`, or install the requirements and run:

```powershell
python -m pip install -r requirements.txt
python autorunner.py
```

Optional initial settings:

```powershell
python autorunner.py --key w --presses 3 --timeout 300
```

Set `SHOW_GUI_ON_STARTUP = False` in `autorunner.py` to start minimized. Closing the panel hides it; use **Quit Application** to exit.

## Rebuild the executable

Close the running copy of AutoRunner, then run `build_exe.bat`. It uses `.venv`, installs the dependencies and PyInstaller, generates the icon, and updates `autorunner.exe` in this folder. Rebuild after source changes if you launch the executable.

## Verification

```powershell
.venv\Scripts\python.exe -m unittest -v test_autorunner
```

The tests mock input controllers and do not send keys or clicks to your desktop. They cover optional Shift holding and release paths, repeated activation/cancellation, fast restarts, held-key repeats, changing keys, mouse activation after the final release, independent holds, Escape, timeouts, disabling mouse hold, injected-event filtering, shutdown, and avoiding Tk calls from background callbacks.

For a game check, activate and stop each hold several times, test them together, and press Escape to release both. Game compatibility must be checked in the game itself.

## Reliability changes

Background input callbacks now queue UI updates for Tk's main thread. Previously, a callback could wait for Tk while holding a lock that Tk itself needed, freezing later input and the settings panel. Windows hooks now queue physical input for the worker instead of doing UI work in the hook. Hold presses/releases share a lock, releases happen immediately when stopping, and the worker checks monotonic deadlines without a stop/restart timer race. Injected key and mouse events are excluded from shortcut detection.
