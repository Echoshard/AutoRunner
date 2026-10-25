# AutoRunner

**Tired of holding down W forever?** Is the W on your keyboard wearing away? Give that little key (and your finger) a break.

AutoRunner does the holding so you can do the exploring. This small Windows accessibility helper holds your movement key, adds optional Shift for sprinting, or holds the left mouse button. It lives in your system tray, remembers your settings, and gives you a friendly ACTIVE / STOPPED toast.

### Give your W key a tiny vacation

[**Download AutoRunner for Windows (.exe)**](https://github.com/Echoshard/AutoRunner/releases/latest/download/autorunner.exe) · [All releases](https://github.com/Echoshard/AutoRunner/releases)

Download `autorunner.exe` into a writable folder and double-click it. No Python installation needed. **MouseClick** is the default: pick your mouse side button and click once to start holding W, then again to stop.

Only one AutoRunner can run in a Windows session at a time. Opening it again brings back the existing settings panel, even if it was hiding in the tray. Closing the panel hides it; **Quit Application** actually exits.

## Use

1. Open `autorunner.exe` and minimize the settings panel to the tray.
2. **Autorun shortcut:** choose **None / Triple W / MouseClick / Both**. **MouseClick** is the default and uses the selected **Mouse button** (Mouse 4 or 5, Mouse 4 only, or Mouse 5 only). A single side-button click toggles the configured key hold and shows the ACTIVE / STOPPED toast. The original click still reaches the foreground application.
   **Triple W** enables three quick taps of W (or your configured held key) to activate; tapping the key again, another movement key, or Space stops autorun. **Both** enables keyboard and mouse shortcuts. **None** disables both autorun shortcuts and releases active autorun. Escape always releases all holds.
   **Sprint:** check **Hold Shift with autorun (sprint)** to hold Shift alongside your selected key. You can change this while autorun is active; unchecking releases the extra Shift immediately. Stopping autorun also releases Shift.
3. **Mouse hold:** click the left mouse button three times within one second, then let go. AutoRunner holds the button after the third release. Click once more to release it. This is a continuous hold, not repeated clicking.
4. **Release both:** press **Escape**, click **Release All Holds**, or choose **Release All Holds** from the tray menu. Quitting also releases both.

Keyboard and mouse holds work independently and can run together. Both stop automatically after the configured timeout (300 seconds by default). Changing the timeout applies to the next activation. Uncheck the mouse option to disable triple-click activation and release any active mouse hold.

The mouse shortcut is global, so triple-clicking in other applications also activates it while enabled. The original clicks still reach the foreground application. The tray icon turns green while either hold is active; the panel shows each hold's status and remaining time.

Some games restrict simulated input. If a game runs as administrator, AutoRunner may need the same privilege level. Overlays are intended for windowed or borderless games; exclusive fullscreen games may hide them.

## Your settings, remembered

Settings save automatically to `autorunner.settings.json` beside the executable (or beside `autorunner.py` when running from source). The selected key, shortcut mode, timeout, Shift option, mouse hold, mouse button, and overlay are restored on startup. Saved settings take precedence over the command-line initial defaults. Active holds are never restored. Delete the JSON file while AutoRunner is closed to reset to defaults.

## Run from source

Use `run.bat`, or install the requirements and run:

```powershell
python -m pip install -r requirements.txt
python autorunner.py
```

Optional initial settings:

```powershell
python autorunner.py --key w --timeout 300
```

Set `SHOW_GUI_ON_STARTUP = False` in `autorunner.py` to start minimized. Closing the panel hides it; use **Quit Application** to exit.

## Rebuild the executable

Close the running copy of AutoRunner, then run `build_exe.bat`. It uses `.venv`, installs the dependencies and PyInstaller, generates the icon, and updates `autorunner.exe` in this folder. Rebuild after source changes if you launch the executable. EXEs and backup EXEs are ignored by Git; downloadable builds live in GitHub Releases.

## Verification

```powershell
.venv\Scripts\python.exe -m unittest -v test_autorunner
```

The tests mock input controllers and do not send keys or clicks to your desktop. They cover single-instance exclusion across real processes, restart after exit, JSON settings, all four shortcut modes, optional Shift holding and release paths, repeated activation/cancellation, fast restarts, held-key repeats, changing keys, mouse activation after the final release, independent holds, Escape, timeouts, disabling mouse hold, injected-event filtering, shutdown, and avoiding Tk calls from background callbacks.

For a game check, activate and stop each hold several times, test them together, and press Escape to release both. Game compatibility must be checked in the game itself.

## Reliability changes

Background input callbacks now queue UI updates for Tk's main thread. Previously, a callback could wait for Tk while holding a lock that Tk itself needed, freezing later input and the settings panel. Windows hooks now queue physical input for the worker instead of doing UI work in the hook. Hold presses/releases share a lock, releases happen immediately when stopping, and the worker checks monotonic deadlines without a stop/restart timer race. Injected key and mouse events are excluded from shortcut detection.
