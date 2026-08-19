import time
import threading
import logging
from autorunner import AutoRunnerApp
from pynput import keyboard

logging.basicConfig(level=logging.INFO)

class MockKey:
    def __init__(self, char=None, name=None):
        self.char = char
        self.name = name

def run_stress_test():
    print("=== STARTING FULL INTERACTIVE KEY SETTING & 10-CYCLE STRESS TEST ===")
    
    app = AutoRunnerApp(default_timeout=5.0, default_presses=3, default_key='w')
    
    # Run Tkinter mainloop in background thread
    tk_thread = threading.Thread(target=app.root.mainloop, daemon=True)
    tk_thread.start()
    
    # Test setting key to 'S' via recording mode
    print("\n[Step 1] Simulating 'Pick Any Key' click and pressing 'S'...")
    app.start_key_recording()
    time.sleep(0.1)
    
    # Press 'S' to bind
    s_key = MockKey(char='s')
    app.on_press(s_key)
    app.on_release(s_key)
    time.sleep(0.1)
    
    assert app.get_canonical_key(app.autorun_key) == 's', f"Expected autorun_key='s', got {app.autorun_key}"
    print("  -> Bound key to 'S' successfully!")
    
    # Now run 10 full on/off cycles with 'S'
    print("\n[Step 2] Executing 10 Full On/Off Cycles with newly bound key 'S'...")
    for cycle in range(1, 11):
        print(f"\n--- Cycle {cycle}/10 (Key: 'S') ---")
        
        # 3 taps of 'S'
        for tap in range(3):
            app.on_press(s_key)
            time.sleep(0.04)
            app.on_release(s_key)
            time.sleep(0.04)
            
        time.sleep(0.15)
        
        with app.lock:
            active = app.autorun_active
        print(f"  Status after 3 taps: {'ACTIVE' if active else 'IDLE'}")
        assert active == True, f"Cycle {cycle} failed to activate on 3 taps of 'S'!"
        
        time.sleep(0.2) # Allow key pulses
        
        # Cancel with 'W' or Space
        w_key = MockKey(char='w')
        app.on_press(w_key)
        time.sleep(0.04)
        app.on_release(w_key)
        time.sleep(0.1)
        
        with app.lock:
            active = app.autorun_active
        print(f"  Status after cancel key ('W'): {'ACTIVE' if active else 'IDLE'}")
        assert active == False, f"Cycle {cycle} failed to cancel!"
        print(f"  Cycle {cycle} PASSED.")
        
    print("\n[Step 3] Testing dynamic key switch to Arrow Up and 5 cycles...")
    app.start_key_recording()
    time.sleep(0.1)
    up_key = keyboard.Key.up
    app.on_press(up_key)
    app.on_release(up_key)
    time.sleep(0.1)
    assert app.autorun_key == keyboard.Key.up
    print("  -> Bound key to UP ARROW successfully!")
    
    for cycle in range(1, 6):
        for tap in range(3):
            app.on_press(up_key)
            time.sleep(0.04)
            app.on_release(up_key)
            time.sleep(0.04)
        time.sleep(0.15)
        with app.lock:
            assert app.autorun_active == True, f"Cycle {cycle} UP ARROW activation failed"
        
        # Cancel with Space
        space_key = keyboard.Key.space
        app.on_press(space_key)
        time.sleep(0.04)
        app.on_release(space_key)
        time.sleep(0.1)
        with app.lock:
            assert app.autorun_active == False, f"Cycle {cycle} UP ARROW cancel failed"
        print(f"  UP ARROW Cycle {cycle} PASSED.")

    print("\n[Step 4] Clean exit test...")
    app.quit_application()
    print("\nSUCCESS: ALL TESTS AND 15 CYCLES PASSED WITHOUT A SINGLE ERROR OR CRASH!")

if __name__ == "__main__":
    run_stress_test()
