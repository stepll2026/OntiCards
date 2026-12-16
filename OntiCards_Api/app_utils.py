"""Flask app helpers: Windows console fix."""
import sys, io, os


def apply_windows_console_fix():
    """Fix Windows console encoding - extracted from app.py."""
    if sys.platform != "win32":
        return
    os.environ["PYTHONIOENCODING"] = "utf-8"
    try:
        import ctypes
        k32 = ctypes.windll.kernel32
        k32.SetConsoleCP(65001); k32.SetConsoleOutputCP(65001)
    except Exception:
        pass

    class _SafeStream(io.TextIOWrapper):
        def write(self, text):
            if isinstance(text, bytes):
                text = text.decode("utf-8", errors="replace")
            try:
                return super().write(text)
            except UnicodeEncodeError:
                try:
                    return super().write(
                        text.encode("gbk", errors="replace").decode("gbk", errors="replace"))
                except Exception:
                    return super().write(
                        text.encode("ascii", errors="replace").decode("ascii"))

    try:
        if hasattr(sys.stdout, "buffer"):
            sys.stdout = _SafeStream(sys.stdout.buffer, encoding="utf-8",
                                     errors="replace", line_buffering=True)
        if hasattr(sys.stderr, "buffer"):
            sys.stderr = _SafeStream(sys.stderr.buffer, encoding="utf-8",
                                     errors="replace", line_buffering=True)
    except Exception:
        pass
