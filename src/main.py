"""Command-line entry point for converting dz configuration to YAML."""

import argparse
import os
import sys

from src.parser import parse_text
from src.yaml_writer import format_yaml


def _discard_stdout() -> None:
    """Prevent a failed buffered write from being retried at shutdown."""
    try:
        descriptor = os.open(os.devnull, os.O_WRONLY)
        try:
            os.dup2(descriptor, sys.stdout.fileno())
        finally:
            os.close(descriptor)
    except (AttributeError, OSError, ValueError):
        pass


def _report_error(error: Exception) -> None:
    """Report an error without emitting a secondary traceback."""
    try:
        sys.stderr.write(f"Ошибка: {error}\n")
        sys.stderr.flush()
    except (OSError, UnicodeError, ValueError):
        try:
            os.write(2, b"Error: input or output failed\n")
        except OSError:
            pass


def _run() -> int:
    """Read the whole input, convert it, and write the complete result."""
    parser = argparse.ArgumentParser(
        description="Преобразовать конфигурацию из стандартного ввода в YAML."
    )
    parser.parse_args()
    text = sys.stdin.read()
    result = format_yaml(parse_text(text))
    result.encode(sys.stdout.encoding or "utf-8", sys.stdout.errors or "strict")
    sys.stdout.write(result)
    sys.stdout.flush()
    return 0


def main() -> int:
    """Return a nonzero status for input, conversion, or output errors."""
    try:
        return _run()
    except (OSError, ValueError, RecursionError, OverflowError) as error:
        _discard_stdout()
        _report_error(error)
        return 1


if __name__ == "__main__":
    sys.exit(main())
