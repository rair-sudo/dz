"""End-to-end checks for the three documented configurations."""

import os
from pathlib import Path
import subprocess
import sys
import unittest

from src.parser import parse_text
from src.yaml_writer import format_yaml


ROOT = Path(__file__).resolve().parent.parent
EXPECTED = {
    "server.conf": {
        "http": {"port": 8080, "workers": 4, "retry_seconds": [5, 10, 30]},
        "backends": [
            {"id": 1, "port": 9000},
            {"id": 2, "port": 9001},
        ],
        "limits": {"max_connections": 1024, "bursts": [16, 32]},
        "flags": {"yes": 1, "no": 0, "true": 1},
        "maintenance": [],
        "overrides": {},
    },
    "sensors.conf": {
        "sampling": {"interval_seconds": 60, "retries": 3},
        "sensors": [
            {"id": 1,
                "limits": {"warning_celsius": 40, "critical_celsius": 75},
                "history_seconds": [10, 20, 30]},
            {"id": 2,
                "limits": {"warning_celsius": 40, "critical_celsius": 75},
                "history_seconds": [5, 60]},
        ],
        "alerts": {"enabled": 1, "channels": [], "metadata": {}},
    },
    "store.conf": {
        "pricing": {"tax_percent": 20, "discount_percent": 10},
        "products": [
            {"id": 1, "unit_price_cents": 1250, "quantity": 3},
            {"id": 2, "unit_price_cents": 250, "quantity": 2},
        ],
        "thresholds_cents": [1000, 2000],
        "coupons": [],
        "extra_charges": {},
    },
}


class ExampleTests(unittest.TestCase):
    """Check parsing, formatting, and the command-line interface."""

    def test_examples(self):
        """Each input yields its expected structure and the same CLI YAML."""
        environment = os.environ.copy()
        environment["PYTHONIOENCODING"] = "utf-8"
        for name, expected in EXPECTED.items():
            with self.subTest(example=name):
                source = (ROOT / "examples" / name).read_text(encoding="utf-8")
                parsed = parse_text(source)
                self.assertEqual(parsed, expected)
                yaml_text = format_yaml(parsed)
                result = subprocess.run(
                    [sys.executable, "-X", "utf8", "-m", "src.main"],
                    input=source,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    env=environment,
                    cwd=ROOT,
                    check=False,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout, yaml_text)


if __name__ == "__main__":
    unittest.main()
