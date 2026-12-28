"""Run with python3 -I -B OntiCards_Api/test/test_app_utils.py -v.

Only the console helper is loaded. No Flask app, database or Windows API is
started; Windows calls are simulated and stream encoding uses real in-memory IO.
"""
import importlib.util
import io
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest import mock


API_ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("console_helper", API_ROOT / "app_utils.py")
app_utils = importlib.util.module_from_spec(spec)
spec.loader.exec_module(app_utils)


class AppSyntaxTest(unittest.TestCase):
    def test_application_and_helper_compile(self):
        for name in ("app.py", "app_utils.py"):
            with self.subTest(name=name):
                compile((API_ROOT / name).read_bytes(), name, "exec")


class WindowsConsoleTest(unittest.TestCase):
    def apply_fix(self, platform="win32", stdout=None, stderr=None, ctypes_stub=None):
        stdout = stdout if stdout is not None else SimpleNamespace(buffer=io.BytesIO())
        stderr = stderr if stderr is not None else SimpleNamespace(buffer=io.BytesIO())
        streams = SimpleNamespace(platform=platform, stdout=stdout, stderr=stderr)
        environment = {"PYTHONIOENCODING": "existing"}
        kernel32 = mock.Mock()
        if ctypes_stub is None:
            ctypes_stub = SimpleNamespace(windll=SimpleNamespace(kernel32=kernel32))
        with mock.patch.object(app_utils, "sys", streams), \
                mock.patch.object(app_utils, "os", SimpleNamespace(environ=environment)), \
                mock.patch.dict(sys.modules, {"ctypes": ctypes_stub}):
            app_utils.apply_windows_console_fix()
        for original, current in ((stdout, streams.stdout), (stderr, streams.stderr)):
            if current is not original:
                self.addCleanup(current.close)
        return streams, environment, kernel32

    def test_non_windows_preserves_streams_and_environment(self):
        for platform in ("linux", "darwin"):
            stdout, stderr = io.StringIO(), io.StringIO()
            streams, environment, kernel32 = self.apply_fix(platform, stdout, stderr)
            self.assertIs(streams.stdout, stdout)
            self.assertIs(streams.stderr, stderr)
            self.assertEqual(environment, {"PYTHONIOENCODING": "existing"})
            self.assertEqual(kernel32.mock_calls, [])

    def test_windows_sets_both_code_pages_and_io_encoding(self):
        streams, environment, kernel32 = self.apply_fix()
        self.assertEqual(environment["PYTHONIOENCODING"], "utf-8")
        self.assertEqual(kernel32.mock_calls, [
            mock.call.SetConsoleCP(65001), mock.call.SetConsoleOutputCP(65001),
        ])
        for stream in (streams.stdout, streams.stderr):
            self.assertEqual(stream.encoding, "utf-8")
            self.assertEqual(stream.errors, "replace")
            self.assertTrue(stream.line_buffering)

    def test_unicode_and_invalid_utf8_bytes_reach_both_buffers(self):
        stdout, stderr = SimpleNamespace(buffer=io.BytesIO()), SimpleNamespace(buffer=io.BytesIO())
        streams, _, _ = self.apply_fix(stdout=stdout, stderr=stderr)
        for original, stream in ((stdout, streams.stdout), (stderr, streams.stderr)):
            self.assertEqual(stream.write("中文🙂\n"), 4)
            self.assertEqual(stream.write(b"invalid:\xff\n"), 10)
            self.assertEqual(
                original.buffer.getvalue(),
                "中文🙂\ninvalid:\ufffd\n".encode("utf-8"),
            )

    def test_missing_windows_api_still_wraps_streams(self):
        streams, _, _ = self.apply_fix(ctypes_stub=SimpleNamespace())
        self.assertIsInstance(streams.stdout, io.TextIOWrapper)
        self.assertIsInstance(streams.stderr, io.TextIOWrapper)

    def test_console_api_exception_does_not_prevent_stream_setup(self):
        kernel32 = mock.Mock()
        kernel32.SetConsoleCP.side_effect = OSError("no console attached")
        streams, _, _ = self.apply_fix(
            ctypes_stub=SimpleNamespace(windll=SimpleNamespace(kernel32=kernel32)),
        )
        self.assertIsInstance(streams.stdout, io.TextIOWrapper)
        self.assertIsInstance(streams.stderr, io.TextIOWrapper)
        kernel32.SetConsoleOutputCP.assert_not_called()

    def test_streams_without_buffers_are_preserved(self):
        stdout, stderr = io.StringIO(), io.StringIO()
        streams, _, _ = self.apply_fix(stdout=stdout, stderr=stderr)
        self.assertIs(streams.stdout, stdout)
        self.assertIs(streams.stderr, stderr)

    def test_one_stream_without_buffer_does_not_block_the_other(self):
        stdout = io.StringIO()
        streams, _, _ = self.apply_fix(stdout=stdout)
        self.assertIs(streams.stdout, stdout)
        self.assertIsInstance(streams.stderr, io.TextIOWrapper)

    def test_unwrappable_stream_is_tolerated(self):
        stdout, stderr = SimpleNamespace(buffer=object()), io.StringIO()
        streams, _, _ = self.apply_fix(stdout=stdout, stderr=stderr)
        self.assertIs(streams.stdout, stdout)
        self.assertIs(streams.stderr, stderr)

    def test_gbk_fallback_replaces_unencodable_characters(self):
        streams, _, _ = self.apply_fix()
        stream = streams.stdout
        stream.reconfigure(encoding="gbk", errors="strict")
        self.assertEqual(stream.write("中文🙂\n"), 4)
        self.assertEqual(stream.buffer.getvalue(), "中文?\n".encode("gbk"))

    def test_ascii_fallback_preserves_write_result(self):
        streams, _, _ = self.apply_fix()
        # Force the legacy fallbacks with a real ASCII encoder: GBK can represent
        # Chinese text but ASCII cannot, so both encoding-error branches run.
        stream = streams.stdout
        stream.reconfigure(encoding="ascii", errors="strict")
        self.assertEqual(stream.write("中文🙂\n"), 4)
        self.assertEqual(stream.buffer.getvalue(), b"???\n")


if __name__ == "__main__":
    unittest.main()
