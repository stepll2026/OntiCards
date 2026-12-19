"""Flask app helpers: Windows console encoding setup."""

import io
import os
import sys


def apply_windows_console_fix():
    """Preserve the Windows console setup used when the app starts."""
    if sys.platform != "win32":
        return

    os.environ["PYTHONIOENCODING"] = "utf-8"
    try:
        import ctypes
        kernel32 = ctypes.windll.kernel32
        kernel32.SetConsoleCP(65001)
        kernel32.SetConsoleOutputCP(65001)
    except Exception:
        pass

    class SafeStreamWrapper(io.TextIOWrapper):
        """安全的流包装器，自动处理编码问题"""

        def write(self, text):
            if isinstance(text, bytes):
                text = text.decode("utf-8", errors="replace")
            try:
                return super().write(text)
            except UnicodeEncodeError:
                try:
                    encoded = text.encode("gbk", errors="replace").decode("gbk", errors="replace")
                    return super().write(encoded)
                except Exception:
                    safe_text = text.encode("ascii", errors="replace").decode("ascii")
                    return super().write(safe_text)

    try:
        if hasattr(sys.stdout, "buffer"):
            sys.stdout = SafeStreamWrapper(
                sys.stdout.buffer,
                encoding="utf-8",
                errors="replace",
                line_buffering=True,
            )
        if hasattr(sys.stderr, "buffer"):
            sys.stderr = SafeStreamWrapper(
                sys.stderr.buffer,
                encoding="utf-8",
                errors="replace",
                line_buffering=True,
            )
    except Exception:
        pass
