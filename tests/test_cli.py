"""End-to-end tests for the dz command-line interface."""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from src.yaml_writer import format_yaml


ROOT = Path(__file__).resolve().parents[1]


def _environment() -> dict:
    """Copy the environment and force UTF-8 for child processes."""
    environment = os.environ.copy()
    environment["PYTHONIOENCODING"] = "utf-8"
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    return environment


def _run_cli(data: bytes = b"", args: tuple = (), cwd: Path = ROOT,
             ioencoding: str = "utf-8"):
    """Run the real module with separate binary standard streams."""
    environment = _environment()
    environment["PYTHONIOENCODING"] = ioencoding
    return subprocess.run(
        [sys.executable, "-X", "utf8", "-m", "src.main", *args],
        input=data,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        cwd=cwd,
        env=environment,
        timeout=20,
        check=False,
    )


def _run_injected(code: str):
    """Exercise a rare CLI failure in a fresh Python subprocess."""
    script = (
        "import sys\n"
        "from src import main\n"
        + code
        + "\nraise SystemExit(main.main())\n"
    )
    return subprocess.run(
        [sys.executable, "-X", "utf8", "-c", script],
        input=b"0x1",
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        cwd=ROOT,
        env=_environment(),
        timeout=20,
        check=False,
    )


class TestCli(unittest.TestCase):
    """Check both successful conversions and failure isolation."""

    def assert_converted(self, result, value):
        """Check status, stderr, and the canonical YAML for a value."""
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, b"")
        actual = result.stdout.decode("utf-8").replace("\r\n", "\n")
        self.assertEqual(actual, format_yaml(value))
        self.assertTrue(actual.endswith("\n"))

    def assert_failed_cleanly(self, result):
        """Check that failure is reported without YAML or a traceback."""
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, b"")
        self.assertTrue(result.stderr)
        self.assertNotIn(b"Traceback", result.stderr)
        self.assertNotIn(b"Exception ignored", result.stderr)

    def test_nested_values_and_constants(self):
        """Resolve constants inside nested arrays and dictionaries."""
        source = (
            b"0x10 -> port;\n"
            b"(0x1, 0x2,) -> values;\n"
            b"$[base: #{port}, nested: ("
            b"$[items: #{values},], (0xA, #{port}),),]"
        )
        expected = {"base": 16, "nested": [{"items": [1, 2]}, [10, 16]]}
        self.assert_converted(_run_cli(source), expected)

    def test_scalar(self):
        """Convert a single hexadecimal scalar."""
        self.assert_converted(_run_cli(b"0x7b"), 123)

    def test_empty_structures(self):
        """Preserve empty arrays and mappings as different values."""
        self.assert_converted(_run_cli(b"()"), [])
        self.assert_converted(_run_cli(b"$[]"), {})

    def test_complete_input_is_consumed(self):
        """Reject invalid material even after a complete value."""
        self.assert_failed_cleanly(_run_cli(b"0x1\n0x2"))

    def test_long_input_is_consumed(self):
        """Read input beyond a typical stream buffer before converting."""
        source = b" " * 100000 + b"0x2a\n"
        self.assert_converted(_run_cli(source), 42)

    def test_deeply_nested_values(self):
        """Convert a moderately deep document without truncating it."""
        depth = 200
        source = b"(" * depth + b"0x1" + b")" * depth
        expected = 1
        for _ in range(depth):
            expected = [expected]
        self.assert_converted(_run_cli(source), expected)

    def test_nonnumeric_input(self):
        """Reject a malformed hexadecimal number without printing YAML."""
        self.assert_failed_cleanly(_run_cli(b"0xG"))

    def test_unknown_constant(self):
        """Reject a reference to an undeclared constant."""
        self.assert_failed_cleanly(_run_cli(b"$[port: #{missing},]"))

    def test_unclosed_construct(self):
        """Reject an unterminated mapping containing an array."""
        self.assert_failed_cleanly(_run_cli(b"$[ports: (0x1, 0x2"))

    def test_invalid_utf8(self):
        """Reject invalid UTF-8 even after an otherwise valid value."""
        self.assert_failed_cleanly(_run_cli(b"0x1\xff"))

    def test_utf8_is_independent_of_environment(self):
        """Ignore text-stream encoding overrides and reject invalid UTF-8."""
        source = b"\xef\xbb\xbf0x2a"
        self.assert_converted(_run_cli(source, ioencoding="cp1252"), 42)
        self.assert_converted(_run_cli(source, ioencoding="utf-16"), 42)
        self.assert_failed_cleanly(
            _run_cli(b"0x1\xff", ioencoding="utf-8:ignore")
        )

    def test_empty_input(self):
        """Reject an empty document without producing partial output."""
        self.assert_failed_cleanly(_run_cli())

    def test_help(self):
        """Show help without reading configuration or writing to stderr."""
        result = _run_cli(args=("--help",))
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stderr, b"")
        self.assertIn(b"usage:", result.stdout.lower())
        self.assertIn(b"--help", result.stdout)

    def test_deterministic_output(self):
        """Repeated invocations of the same document produce equal bytes."""
        source = b"0x2a -> n; $[b: #{n}, a: (0x1, 0x2,),]"
        first = _run_cli(source)
        second = _run_cli(source)
        self.assert_converted(first, {"b": 42, "a": [1, 2]})
        self.assert_converted(second, {"b": 42, "a": [1, 2]})
        self.assertEqual(first.stdout, second.stdout)

    def test_project_path_and_cwd_with_spaces(self):
        """Run the actual module from a copied project path with spaces."""
        with tempfile.TemporaryDirectory(prefix="dz path with spaces ") as tmp:
            project = Path(tmp) / "project folder"
            project.mkdir()
            shutil.copytree(ROOT / "src", project / "src")
            result = _run_cli(b"$[value: 0x2a,]", cwd=project)
        self.assert_converted(result, {"value": 42})

    def test_stdout_uses_utf8_despite_text_encoding(self):
        """Write UTF-8 bytes even if a text wrapper uses another encoding."""
        code = (
            "sys.stdout.reconfigure(encoding='ascii', errors='strict')\n"
            "main.format_yaml = lambda value: '\\u2603\\n'"
        )
        result = _run_injected(code)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.decode("utf-8"), "\u2603\n")

    def test_missing_standard_streams(self):
        """Report unavailable streams without a traceback."""
        for code in ("sys.stdin = None", "sys.stdout = None"):
            with self.subTest(code=code):
                self.assert_failed_cleanly(_run_injected(code))

    def test_stderr_encoding_failure(self):
        """Fall back to an ASCII diagnostic if stderr cannot encode it."""
        code = (
            "sys.stderr.reconfigure(encoding='ascii', errors='strict')\n"
            "def fail(text):\n"
            "    raise ValueError('\\u2603')\n"
            "main.parse_text = fail"
        )
        self.assert_failed_cleanly(_run_injected(code))

    def test_depth_failure(self):
        """Report recursion limits without a traceback or partial output."""
        code = (
            "def fail(text):\n"
            "    raise RecursionError('nesting limit')\n"
            "main.parse_text = fail"
        )
        self.assert_failed_cleanly(_run_injected(code))

    def test_formatter_write_failure(self):
        """Report a formatter failure before starting the output."""
        code = (
            "def fail(value):\n"
            "    raise OSError('write failed')\n"
            "main.format_yaml = fail"
        )
        self.assert_failed_cleanly(_run_injected(code))

    def test_broken_stdout_pipe(self):
        """Avoid a traceback when the stdout consumer closes early."""
        command = [sys.executable, "-X", "utf8", "-m", "src.main"]
        with subprocess.Popen(
            command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, cwd=ROOT, env=_environment(),
        ) as process:
            process.stdout.close()
            process.stdout = None
            _, stderr = process.communicate(input=b"0x1", timeout=20)
        self.assertNotEqual(process.returncode, 0)
        self.assertTrue(stderr)
        self.assertNotIn(b"Traceback", stderr)
        self.assertNotIn(b"Exception ignored", stderr)

    @unittest.skipUnless(Path("/dev/full").exists(), "requires /dev/full")
    def test_stdout_write_failure(self):
        """Return an error if the output destination rejects a write."""
        command = [sys.executable, "-X", "utf8", "-m", "src.main"]
        with open("/dev/full", "wb") as output:
            result = subprocess.run(
                command, input=b"0x1", stdout=output,
                stderr=subprocess.PIPE, cwd=ROOT, env=_environment(),
                timeout=20, check=False,
            )
        self.assertNotEqual(result.returncode, 0)
        self.assertTrue(result.stderr)
        self.assertNotIn(b"Traceback", result.stderr)
        self.assertNotIn(b"Exception ignored", result.stderr)

    @unittest.skipUnless(os.name == "nt", "requires Windows cmd.exe")
    def test_windows_batch_redirection(self):
        """Run the batch wrapper with redirected files in a spaced path."""
        with tempfile.TemporaryDirectory(prefix="dz path with spaces ") as tmp:
            project = Path(tmp) / "project folder"
            project.mkdir()
            shutil.copytree(ROOT / "src", project / "src")
            shutil.copy2(ROOT / "run.bat", project / "run.bat")
            (project / "input.conf").write_text("0x2a", encoding="utf-8")
            result = subprocess.run(
                ["cmd.exe", "/d", "/c",
                 "run.bat < input.conf > result.yaml"],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                cwd=project, env=_environment(), timeout=20, check=False,
            )
            output = (project / "result.yaml").read_text(encoding="utf-8")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, b"")
        self.assertEqual(result.stderr, b"")
        self.assertEqual(output, format_yaml(42))


if __name__ == "__main__":
    unittest.main()
