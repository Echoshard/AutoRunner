"""Headless regression tests: no real input or desktop windows."""
import logging
import queue
import threading
import time
import unittest
import json
import tempfile
import subprocess
import sys
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from autorunner import AutoRunnerApp, keyboard, mouse
from single_instance import SingleInstance


class AutoRunnerTests(unittest.TestCase):
    def setUp(self):
        logging.disable(logging.CRITICAL)
        self.app = app = AutoRunnerApp.__new__(AutoRunnerApp)
        app.lock = threading.RLock()
        app.running = True
        app.ui_tasks = queue.SimpleQueue()
        app.input_events = queue.SimpleQueue()
        app.hold_worker_event = threading.Event()
        app.autorun_active = False
        app.hold_shift_enabled = False
        app.keyboard_shortcuts_enabled = True
        app.activation_mode = 'Both'
        app.selected_mouse_toggle = 'Mouse 4 or 5'
        app.shift_held = False
        app.autorun_key = 'w'
        app.autorun_timeout = 300
        app.presses_required = 3
        app.key_press_timestamps = []
        app.physically_down_keys = set()
        app.is_recording_key = False
        app.stop_timer_end_time = 0
        app.mouse_hold_active = False
        app.mouse_hold_pending = False
        app.mouse_hold_end_time = 0
        app.mouse_hold_enabled = True
        app.autorun_mouse_buttons = (mouse.Button.x1, mouse.Button.x2)
        app.side_buttons_down = set()
        app.mouse_click_timestamps = []
        app.left_button_down = False
        app.keyboard_controller = Mock()
        app.mouse_controller = Mock()
        app.root = Mock()
        app.listener = Mock()
        app.mouse_listener = Mock()
        app.icon = Mock()

    def tearDown(self):
        self.app.running = False
        self.app.hold_worker_event.set()
        logging.disable(logging.NOTSET)

    def tap(self, key='w'):
        self.app.on_press(key)
        self.app.on_release(key)

    def click(self, button=mouse.Button.left):
        self.app.on_click(0, 0, button, True)
        self.app.on_click(0, 0, button, False)

    def activate_mouse(self):
        for _ in range(3):
            self.click()
        self.app._hold_tick()
        self.assertTrue(self.app.mouse_hold_active)

    def test_100_rapid_autorun_cycles_and_immediate_cancel(self):
        for _ in range(100):
            for _ in range(3):
                self.tap()
            self.assertTrue(self.app.autorun_active)
            self.app._hold_tick()
            self.tap()
            self.assertFalse(self.app.autorun_active)
        self.assertEqual(self.app.keyboard_controller.release.call_count, 100)

    def test_key_repeat_does_not_activate_or_cancel(self):
        for _ in range(20):
            self.app.on_press('w')
        self.assertFalse(self.app.autorun_active)
        self.app.on_release('w')
        self.tap()
        self.app.on_press('w')
        self.assertTrue(self.app.autorun_active)
        for _ in range(20):
            self.app.on_press('w')
        self.assertTrue(self.app.autorun_active)
        self.app.on_release('w')
        self.app._hold_tick()
        self.app.keyboard_controller.press.assert_called_with('w')

    def test_mouse_only_ignores_keyboard_but_mouse_toggles_and_escape_still_work(self):
        self.app.keyboard_shortcuts_enabled = False
        for _ in range(3):
            self.tap()
        self.assertFalse(self.app.autorun_active)
        self.app.hold_shift_enabled = True
        self.click(mouse.Button.x1)
        self.app._hold_tick()
        self.app.keyboard_controller.press.assert_any_call('w')
        self.app.keyboard_controller.press.assert_any_call(keyboard.Key.shift)
        for key in ('w', 'a', 's', 'd', keyboard.Key.up, keyboard.Key.space):
            self.tap(key)
            self.assertTrue(self.app.autorun_active)
        self.click(mouse.Button.x2)
        self.assertFalse(self.app.autorun_active)
        self.click(mouse.Button.x1)
        self.app._hold_tick()
        self.tap(keyboard.Key.esc)
        self.assertFalse(self.app.autorun_active)
        self.assertFalse(self.app.shift_held)

    def test_mode_change_clears_partial_activation_and_can_be_reenabled(self):
        self.tap()
        self.tap()
        self.app.activation_mode_var = Mock()
        self.app.activation_mode_var.get.return_value = 'MouseClick'
        self.app.on_activation_mode_changed()
        self.assertEqual(self.app.key_press_timestamps, [])
        self.tap()
        self.assertFalse(self.app.autorun_active)
        self.app.activation_mode_var.get.return_value = 'Triple W'
        self.app.on_activation_mode_changed()
        self.tap()
        self.assertFalse(self.app.autorun_active)
        self.tap()
        self.tap()
        self.assertTrue(self.app.autorun_active)

    def test_all_four_activation_modes_route_keyboard_and_selected_mouse(self):
        self.app.activation_mode_var = Mock()
        self.app.selected_mouse_toggle = 'Mouse 5 only'
        for mode, keyboard_enabled, mouse_enabled in (
            ('None', False, False), ('Triple W', True, False),
            ('MouseClick', False, True), ('Both', True, True),
        ):
            with self.subTest(mode=mode):
                self.app.stop_all()
                self.app.activation_mode_var.get.return_value = mode
                self.app.on_activation_mode_changed()
                self.tap()
                self.tap()
                self.assertFalse(self.app.autorun_active)
                self.tap()
                self.assertEqual(self.app.autorun_active, keyboard_enabled)
                self.app.stop_all()
                self.click(mouse.Button.x1)
                self.assertFalse(self.app.autorun_active)
                self.click(mouse.Button.x2)
                self.assertEqual(self.app.autorun_active, mouse_enabled)

    def test_none_releases_active_autorun_and_shift(self):
        self.app.hold_shift_enabled = True
        self.app.start_autorun()
        self.app._hold_tick()
        self.app.activation_mode_var = Mock(get=Mock(return_value='None'))
        self.app.on_activation_mode_changed()
        self.assertFalse(self.app.autorun_active)
        self.assertFalse(self.app.shift_held)

    def test_mouse_only_still_allows_picking_the_held_key(self):
        self.app.keyboard_shortcuts_enabled = False
        self.app.is_recording_key = True
        self.tap(keyboard.Key.up)
        self.assertEqual(self.app.autorun_key, keyboard.Key.up)
        self.click(mouse.Button.x1)
        self.app._hold_tick()
        self.app.keyboard_controller.press.assert_called_with(keyboard.Key.up)

    def test_shift_option_holds_modifier_before_movement_and_releases_both(self):
        self.app.hold_shift_enabled = True
        self.click(mouse.Button.x1)
        self.app._hold_tick()
        self.assertEqual(self.app.keyboard_controller.press.call_args_list, [
            ((keyboard.Key.shift,),), (('w',),),
        ])
        self.click(mouse.Button.x1)
        self.assertEqual(self.app.keyboard_controller.release.call_args_list, [
            (('w',),), ((keyboard.Key.shift,),),
        ])
        self.assertFalse(self.app.shift_held)

    def test_shift_is_released_by_every_autorun_stop_path(self):
        for stop in ('escape', 'cancel_key', 'timeout', 'key_change', 'release_all', 'shutdown'):
            with self.subTest(stop=stop):
                self.app.running = True
                self.app.hold_shift_enabled = True
                self.app.start_autorun()
                self.app._hold_tick()
                self.app.keyboard_controller.release.reset_mock()
                if stop == 'escape':
                    self.tap(keyboard.Key.esc)
                elif stop == 'cancel_key':
                    self.tap('s')
                elif stop == 'timeout':
                    self.app.stop_timer_end_time = 0
                    self.app._hold_tick()
                elif stop == 'key_change':
                    self.app.set_autorun_key('e')
                elif stop == 'release_all':
                    self.app.stop_all()
                else:
                    self.app.quit_application()
                self.app.keyboard_controller.release.assert_any_call(keyboard.Key.shift)
                self.assertFalse(self.app.shift_held)
                self.assertFalse(self.app.autorun_active)

    def test_shift_checkbox_changes_active_hold_without_stopping_movement(self):
        self.app.hold_shift_var = Mock()
        self.app.start_autorun()
        self.app._hold_tick()
        self.app.keyboard_controller.press.assert_called_once_with('w')
        self.app.hold_shift_var.get.return_value = True
        self.app.on_hold_shift_changed()
        self.app._hold_tick()
        self.assertTrue(self.app.shift_held)
        self.app.hold_shift_var.get.return_value = False
        self.app.on_hold_shift_changed()
        self.app.keyboard_controller.release.assert_called_once_with(keyboard.Key.shift)
        self.assertTrue(self.app.autorun_active)
        self.assertFalse(self.app.shift_held)

    def test_shift_as_primary_key_is_not_duplicated_or_released_by_checkbox(self):
        self.app.autorun_key = keyboard.Key.shift
        self.app.hold_shift_enabled = True
        self.app.start_autorun()
        self.app._hold_tick()
        self.app.keyboard_controller.press.assert_called_once_with(keyboard.Key.shift)
        self.app.hold_shift_var = Mock()
        self.app.hold_shift_var.get.return_value = False
        self.app.on_hold_shift_changed()
        self.app.keyboard_controller.release.assert_not_called()
        self.app.stop_all()
        self.app.keyboard_controller.release.assert_called_once_with(keyboard.Key.shift)

    def test_slow_key_taps_do_not_activate(self):
        with patch('autorunner.time.monotonic', side_effect=[0, 1, 2]):
            for _ in range(3):
                self.tap()
        self.assertFalse(self.app.autorun_active)

    def test_key_change_releases_old_key_before_restart(self):
        self.app.start_autorun()
        self.app._hold_tick()
        self.app.set_autorun_key(keyboard.Key.up)
        self.app.keyboard_controller.release.assert_called_with('w')
        for _ in range(3):
            self.tap(keyboard.Key.up)
        self.app._hold_tick()
        self.app.keyboard_controller.press.assert_called_with(keyboard.Key.up)
        self.tap('s')
        self.assertFalse(self.app.autorun_active)

    def test_mouse_starts_after_third_release_and_presses_only_once(self):
        self.click()
        self.click()
        self.app.on_click(0, 0, mouse.Button.left, True)
        self.app._hold_tick()
        self.app.mouse_controller.press.assert_not_called()
        self.app.on_click(0, 0, mouse.Button.left, False)
        self.app._hold_tick()
        for _ in range(20):
            self.app._hold_tick()
        self.app.mouse_controller.press.assert_called_once_with(mouse.Button.left)
        self.assertTrue(self.app.mouse_hold_active)

    def test_100_mouse_hold_release_cycles(self):
        for _ in range(100):
            self.activate_mouse()
            self.click()
            self.assertFalse(self.app.mouse_hold_active)
        self.assertEqual(self.app.mouse_controller.release.call_count, 100)

    def test_slow_mouse_clicks_and_other_buttons_do_not_activate(self):
        for _ in range(3):
            self.click(mouse.Button.right)
        with patch('autorunner.time.monotonic', side_effect=[0, 1.1, 2.2]):
            for _ in range(3):
                self.click()
        self.assertFalse(self.app.mouse_hold_active)

    def test_holds_are_independent_and_escape_releases_both(self):
        self.app.start_autorun()
        self.activate_mouse()
        self.click()
        self.assertTrue(self.app.autorun_active)
        self.activate_mouse()
        self.tap('s')
        self.assertTrue(self.app.mouse_hold_active)
        self.app.start_autorun()
        self.tap(keyboard.Key.esc)
        self.assertFalse(self.app.autorun_active)
        self.assertFalse(self.app.mouse_hold_active)

    def test_auto_stop_both_and_restart(self):
        self.app.start_autorun()
        self.activate_mouse()
        self.app.stop_timer_end_time = time.monotonic() - 1
        self.app.mouse_hold_end_time = time.monotonic() - 1
        self.app._hold_tick()
        self.assertFalse(self.app.autorun_active)
        self.assertFalse(self.app.mouse_hold_active)
        self.app.start_autorun()
        self.activate_mouse()
        self.assertTrue(self.app.autorun_active)

    def test_disable_mouse_releases_and_prevents_activation(self):
        self.activate_mouse()
        self.app.mouse_enabled_var = Mock()
        self.app.mouse_enabled_var.get.return_value = False
        self.app.on_mouse_enabled_changed()
        for _ in range(3):
            self.click()
        self.assertFalse(self.app.mouse_hold_active)

    def test_injected_inputs_are_filtered(self):
        self.assertFalse(self.app.win32_event_filter(0, SimpleNamespace(flags=0x10)))
        self.assertTrue(self.app.win32_event_filter(0, SimpleNamespace(flags=0)))
        for flag in (1, 2, 3):
            self.assertFalse(self.app.win32_mouse_event_filter(0, SimpleNamespace(flags=flag)))
        self.assertTrue(self.app.win32_mouse_event_filter(0, SimpleNamespace(flags=0)))

    def test_background_callbacks_never_call_tk(self):
        self.app.start_autorun()
        self.app.stop_autorun()
        self.app.set_autorun_key('s')
        self.app.show_window()
        self.assertEqual(self.app.root.mock_calls, [])
        self.assertFalse(self.app.ui_tasks.empty())

    def test_real_worker_restarts_after_fast_stop_start(self):
        worker = threading.Thread(target=self.app._persistent_key_hold_worker, daemon=True)
        worker.start()
        try:
            for _ in range(25):
                self.app.start_autorun()
                self.app.stop_autorun()
            pressed = threading.Event()
            self.app.keyboard_controller.press.side_effect = lambda key: pressed.set()
            self.app.enqueue_input(self.app.start_autorun)
            self.assertTrue(pressed.wait(1), 'Worker lost the restart wakeup')
        finally:
            self.app.running = False
            self.app.hold_worker_event.set()
            worker.join(1)
        self.assertFalse(worker.is_alive())

    def test_shutdown_releases_both_and_prevents_restart(self):
        self.app.start_autorun()
        self.activate_mouse()
        self.app.quit_application()
        self.assertFalse(self.app.autorun_active)
        self.assertFalse(self.app.mouse_hold_active)
        self.app.start_autorun()
        self.assertFalse(self.app.autorun_active)
        self.app.listener.stop.assert_called_once()
        self.app.mouse_listener.stop.assert_called_once()

    def test_each_side_button_toggles_autorun_for_100_cycles(self):
        for button in (mouse.Button.x1, mouse.Button.x2):
            for _ in range(100):
                self.click(button)
                self.assertTrue(self.app.autorun_active)
                self.app._hold_tick()
                self.click(button)
                self.assertFalse(self.app.autorun_active)

    def test_side_button_down_toggles_once_and_release_does_not_toggle(self):
        for _ in range(5):
            self.app.on_click(0, 0, mouse.Button.x1, True)
        self.assertTrue(self.app.autorun_active)
        self.app.on_click(0, 0, mouse.Button.x1, False)
        self.assertTrue(self.app.autorun_active)
        self.click(mouse.Button.x2)
        self.assertFalse(self.app.autorun_active)

    def test_side_button_selection_and_disabled_mode(self):
        self.app.mouse_toggle_var = Mock()
        self.app.mouse_toggle_var.get.return_value = 'Mouse 5 only'
        self.app.on_mouse_toggle_changed()
        self.click(mouse.Button.x1)
        self.assertFalse(self.app.autorun_active)
        self.click(mouse.Button.x2)
        self.assertTrue(self.app.autorun_active)
        self.app.stop_all()
        self.app.mouse_toggle_var.get.return_value = 'Disabled'
        self.app.on_mouse_toggle_changed()
        self.click(mouse.Button.x1)
        self.click(mouse.Button.x2)
        self.assertFalse(self.app.autorun_active)

    def test_side_buttons_do_not_change_left_hold_or_key_binding(self):
        self.activate_mouse()
        self.click(mouse.Button.x1)
        self.click(mouse.Button.x2)
        self.assertTrue(self.app.mouse_hold_active)
        self.assertFalse(self.app.autorun_active)
        self.app.is_recording_key = True
        self.click(mouse.Button.x1)
        self.assertFalse(self.app.autorun_active)
        self.assertEqual(self.app.autorun_key, 'w')

    def test_side_button_toasts_queued_on_start_and_stop(self):
        self.app._update_toast_ui = Mock()
        self.click(mouse.Button.x1)
        self.click(mouse.Button.x2)
        self.app._update_toast_ui.assert_not_called()
        while not self.app.ui_tasks.empty():
            self.app.ui_tasks.get_nowait()()
        self.assertEqual(self.app._update_toast_ui.call_args_list, [
            (('AutoRun (W): ACTIVE', '#2ecc71'),),
            (('AutoRun (W): STOPPED', '#e74c3c'),),
        ])


class SingleInstanceTests(unittest.TestCase):
    def test_second_process_is_blocked_and_restart_succeeds_after_close(self):
        name = 'Local\\AutoRunner.Test.' + uuid.uuid4().hex
        guard = SingleInstance(name)
        script = ('from single_instance import SingleInstance; import sys; '
                  'guard = SingleInstance(sys.argv[1]); '
                  'print(guard.acquire()); guard.close()')
        def child():
            return subprocess.check_output([sys.executable, '-c', script, name],
                                           text=True, cwd=Path(__file__).parent, timeout=10).strip()
        try:
            self.assertTrue(guard.acquire())
            self.assertTrue(guard.acquire())
            self.assertEqual(child(), 'False')
        finally:
            guard.close()
        self.assertEqual(child(), 'True')
        guard.close()

    def test_process_exit_removes_guard_without_stale_lock(self):
        name = 'Local\\AutoRunner.Test.' + uuid.uuid4().hex
        result = subprocess.check_output([
            sys.executable, '-c',
            'from single_instance import SingleInstance; import sys; '
            'guard = SingleInstance(sys.argv[1]); print(guard.acquire())', name,
        ], text=True, cwd=Path(__file__).parent, timeout=10).strip()
        self.assertEqual(result, 'True')
        guard = SingleInstance(name)
        try:
            self.assertTrue(guard.acquire())
        finally:
            guard.close()


class SettingsTests(unittest.TestCase):
    def test_key_types_round_trip(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'settings.json'
            for key in ('w', 'e', keyboard.Key.up, keyboard.Key.shift_r, keyboard.KeyCode.from_vk(65)):
                with self.subTest(key=key):
                    path.write_text(json.dumps({'autorun_key': AutoRunnerApp.encode_key(key)}))
                    self.assertEqual(AutoRunnerApp.load_settings(path)['autorun_key'], key)

    def test_invalid_values_are_ignored_without_losing_valid_preferences(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'settings.json'
            path.write_text(json.dumps({
                'hold_shift': True, 'keyboard_shortcuts': 'false',
                'activation_taps': True, 'timeout_seconds': -1,
                'mouse_toggle': ['bad'], 'autorun_key': {'type': 'special', 'value': 'bad'},
                'autorun_active': True,
            }))
            self.assertEqual(AutoRunnerApp.load_settings(path), {'hold_shift': True})

    def test_missing_corrupt_and_non_object_files_use_defaults(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'settings.json'
            self.assertEqual(AutoRunnerApp.load_settings(path), {})
            for content in ('{unfinished', '[]', 'null'):
                path.write_text(content)
                with self.assertLogs(level='ERROR') if content == '{unfinished' else patch('autorunner.logging.exception'):
                    self.assertEqual(AutoRunnerApp.load_settings(path), {})

    def test_save_is_atomic_and_preserves_existing_file_on_failure(self):
        with tempfile.TemporaryDirectory() as directory:
            app = AutoRunnerApp.__new__(AutoRunnerApp)
            app.lock = threading.RLock()
            app.settings_path = Path(directory) / 'settings.json'
            app.autorun_key = keyboard.Key.up
            for name, value in {
                'timeout_var': 120, 'hold_shift_var': True,
                'activation_mode_var': 'MouseClick', 'mouse_enabled_var': False,
                'mouse_toggle_var': 'Mouse 5 only', 'show_overlay_var': False,
            }.items():
                setattr(app, name, Mock(get=Mock(return_value=value)))
            app.save_settings()
            saved = app.settings_path.read_text()
            self.assertEqual(AutoRunnerApp.load_settings(app.settings_path), {
                'autorun_key': keyboard.Key.up, 'timeout_seconds': 120,
                'hold_shift': True, 'activation_mode': 'MouseClick', 'mouse_hold_enabled': False,
                'mouse_toggle': 'Mouse 5 only', 'show_overlay': False,
            })
            with patch('autorunner.os.replace', side_effect=OSError('locked')), self.assertLogs(level='ERROR'):
                app.save_settings()
            self.assertEqual(app.settings_path.read_text(), saved)
            self.assertEqual(list(Path(directory).iterdir()), [app.settings_path])


if __name__ == '__main__':
    unittest.main()
