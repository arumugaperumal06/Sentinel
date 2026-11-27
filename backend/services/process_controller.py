import ctypes
import math
import os
from ctypes import wintypes

import psutil


WM_CLOSE = 0x0010

# Conservative denylist for our initial implementation.
PROTECTED_PROCESS_NAMES = {
    "system",
    "registry",
    "smss.exe",
    "csrss.exe",
    "wininit.exe",
    "services.exe",
    "lsass.exe",
    "winlogon.exe",
    "svchost.exe",
    "dwm.exe",
    "explorer.exe"
}


class ProcessControlError(Exception):
    pass


class ProcessController:

    def __init__(self):

        if os.name != "nt":
            raise OSError(
                "ProcessController requires Windows."
            )

        # Load the Windows user interface library.
        self._user32 = ctypes.WinDLL(
            "user32",
            use_last_error=True
        )

        # Define the callback type used by EnumWindows.
        self._WNDENUMPROC = ctypes.WINFUNCTYPE(
            wintypes.BOOL,
            wintypes.HWND,
            wintypes.LPARAM
        )

        # Configure EnumWindows.
        self._enum_windows = self._user32.EnumWindows
        self._enum_windows.argtypes = [
            self._WNDENUMPROC,
            wintypes.LPARAM
        ]
        self._enum_windows.restype = wintypes.BOOL

        # Configure GetWindowThreadProcessId.
        self._get_window_thread_process_id = (
            self._user32.GetWindowThreadProcessId
        )

        self._get_window_thread_process_id.argtypes = [
            wintypes.HWND,
            ctypes.POINTER(wintypes.DWORD)
        ]

        self._get_window_thread_process_id.restype = (
            wintypes.DWORD
        )

        # Configure PostMessageW.
        self._post_message = self._user32.PostMessageW

        self._post_message.argtypes = [
            wintypes.HWND,
            wintypes.UINT,
            wintypes.WPARAM,
            wintypes.LPARAM
        ]

        self._post_message.restype = wintypes.BOOL

    def _find_process_windows(self, target_pid: int):

        windows = []

        def callback(hwnd, lparam):

            window_pid = wintypes.DWORD()

            self._get_window_thread_process_id(
                hwnd,
                ctypes.byref(window_pid)
            )

            if window_pid.value == target_pid:
                windows.append(hwnd)

            return True

        callback_function = self._WNDENUMPROC(callback)

        success = self._enum_windows(
            callback_function,
            0
        )

        if not success:
            error_code = ctypes.get_last_error()

            raise ProcessControlError(
                f"Windows window enumeration failed: {error_code}"
            )

        return windows

    def request_graceful_close(
        self,
        pid: int,
        expected_create_time: float
    ):

        if pid <= 0 or pid == os.getpid():
            raise ProcessControlError(
                "Invalid or protected process ID."
            )

        try:
            process = psutil.Process(pid)

            actual_create_time = process.create_time()
            process_name = process.name()

        except psutil.NoSuchProcess:
            raise ProcessControlError(
                "The requested process no longer exists."
            )

        except psutil.AccessDenied:
            raise ProcessControlError(
                "Access denied while inspecting the process."
            )

        # Verify that this is still the process selected by the client.
        if not math.isclose(
            actual_create_time,
            expected_create_time,
            rel_tol=0,
            abs_tol=0.01
        ):
            raise ProcessControlError(
                "Process identity mismatch. The PID may have been reused."
            )

        if process_name.casefold() in PROTECTED_PROCESS_NAMES:
            raise ProcessControlError(
                "This process is protected by Sentinel."
            )

        # Find all top-level windows owned by the selected PID.
        windows = self._find_process_windows(pid)

        if not windows:
            return {
                "status": "no_window_found",
                "pid": pid,
                "process_name": process_name,
                "message": (
                    "No top-level window was found. "
                    "Graceful GUI closure is unavailable for this process."
                )
            }

        # Recheck process identity immediately before sending messages.
        if (
            not process.is_running()
            or not math.isclose(
                process.create_time(),
                expected_create_time,
                rel_tol=0,
                abs_tol=0.01
            )
        ):
            raise ProcessControlError(
                "The selected process changed or exited before the close request."
            )

        notified = 0
        failed = []

        for hwnd in windows:

            success = self._post_message(
                hwnd,
                WM_CLOSE,
                0,
                0
            )

            if success:
                notified += 1

            else:
                failed.append(ctypes.get_last_error())

        if notified == 0:
            raise ProcessControlError(
                f"Could not send WM_CLOSE. Windows errors: {failed}"
            )

        return {
            "status": "close_requested",
            "pid": pid,
            "process_name": process_name,
            "windows_found": len(windows),
            "windows_notified": notified,
            "message": (
                "WM_CLOSE was queued. "
                "Process exit has not yet been confirmed."
            )
        }