import subprocess
import sys
from unittest import TestCase, main
from unittest.mock import Mock, patch
from uuid import uuid4

import AutoChecker as ac


class LauncherInstanceTest(TestCase):
    def test_mutex_blocks_second_process_and_is_released_on_termination(self):
        mutex_name = rf"Global\GreenPo.AutoChecker.Test.{uuid4().hex}"
        command = (
            "import sys, AutoChecker as ac; "
            "mutex = ac._try_acquire_launcher_mutex(sys.argv[1]); "
            "print('locked' if mutex else 'duplicate', flush=True); "
            "sys.stdin.read()"
        )
        with subprocess.Popen(
            [sys.executable, "-B", "-c", command, mutex_name],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, creationflags=subprocess.CREATE_NO_WINDOW,
        ) as first:
            try:
                # communicate with a timeout in a second process to exercise
                # the same named object without starting AutoChecker hardware.
                self.assertEqual(first.stdout.readline().strip(), "locked")
                duplicate = subprocess.run(
                    [sys.executable, "-B", "-c", command, mutex_name],
                    input="", capture_output=True, text=True, timeout=30,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                )
                self.assertEqual(duplicate.returncode, 0, duplicate.stderr)
                self.assertEqual(duplicate.stdout.strip(), "duplicate")
            finally:
                first.terminate()
                first.wait(timeout=10)

        fresh = ac._try_acquire_launcher_mutex(mutex_name)
        self.assertIsNotNone(fresh)
        kernel32, handle = fresh
        kernel32.CloseHandle(handle)

    def test_missing_or_hidden_console_is_not_activated(self):
        user32 = Mock()
        user32.EnumWindows.side_effect = lambda callback, _: callback(101, 0)
        user32.IsWindowVisible.return_value = False
        with patch.object(ac.ctypes, "WinDLL", return_value=user32):
            ac._activate_running_console()
        user32.SetForegroundWindow.assert_not_called()
        user32.ShowWindowAsync.assert_not_called()
        user32.FlashWindowEx.assert_not_called()

    def test_minimized_console_is_restored_and_flashed_if_focus_is_denied(self):
        user32 = Mock()
        user32.EnumWindows.side_effect = lambda callback, _: callback(101, 0)
        user32.IsWindowVisible.return_value = True
        user32.IsIconic.return_value = True
        user32.SetForegroundWindow.return_value = False

        def copy_value(value):
            def read_window_string(_hwnd, buffer, _length):
                buffer.value = value
                return len(value)
            return read_window_string

        user32.GetClassNameW.side_effect = copy_value("ConsoleWindowClass")
        user32.GetWindowTextW.side_effect = copy_value(f"Administrator: {ac.LAUNCHER_CONSOLE_TITLE}")
        with patch.object(ac.ctypes, "WinDLL", return_value=user32):
            ac._activate_running_console()
        user32.ShowWindowAsync.assert_called_once_with(101, 9)
        user32.SetForegroundWindow.assert_called_once_with(101)
        user32.FlashWindowEx.assert_called_once()


if __name__ == "__main__":
    main()
