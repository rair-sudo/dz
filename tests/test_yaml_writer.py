"""Standard-library tests for the YAML block-style writer."""

import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

from src.yaml_writer import format_yaml


class IntegerSubclass(int):
    """An int subclass used to ensure integers are checked by exact type."""


class TestYamlWriter(unittest.TestCase):
    """Check the output contract and error handling."""

    def test_root_integer_and_decimal_notation(self):
        """Root integers are decimal and have exactly one final newline."""
        self.assertEqual(format_yaml(0), "0\n")
        self.assertEqual(format_yaml(0xA), "10\n")
        self.assertEqual(format_yaml(1234567890), "1234567890\n")
        self.assertEqual(format_yaml(10 ** 18 + 1), "1000000000000000001\n")

    def test_empty_containers_at_root(self):
        """Empty root collections use YAML flow tokens."""
        self.assertEqual(format_yaml([]), "[]\n")
        self.assertEqual(format_yaml({}), "{}\n")

    def test_root_list_and_empty_values(self):
        """List scalars and empty collections appear after the dash."""
        self.assertEqual(
            format_yaml([0, 12, [], {}, 3]),
            "- 0\n- 12\n- []\n- {}\n- 3\n",
        )

    def test_root_mapping_and_empty_values(self):
        """Mapping keys are quoted and empty collections stay inline."""
        self.assertEqual(
            format_yaml({"a": 1, "empty_list": [], "empty_map": {}}),
            '"a": 1\n"empty_list": []\n"empty_map": {}\n',
        )

    def test_nested_mappings(self):
        """Nested mapping levels use two spaces of indentation."""
        self.assertEqual(
            format_yaml({"outer": {"inner": {"number": 12}}}),
            '"outer":\n  "inner":\n    "number": 12\n',
        )

    def test_nested_lists(self):
        """A nonempty list item uses a dash on its own line."""
        self.assertEqual(
            format_yaml([[1, [2, 3]], []]),
            "-\n  - 1\n  -\n    - 2\n    - 3\n- []\n",
        )

    def test_mixed_containers(self):
        """Dictionaries and lists can alternate at any level."""
        value = {
            "nodes": [{"a": 1, "b": [2, {}, []]}, [3]],
            "last": {},
        }
        expected = (
            '"nodes":\n'
            '  -\n'
            '    "a": 1\n'
            '    "b":\n'
            '      - 2\n'
            '      - {}\n'
            '      - []\n'
            '  -\n'
            '    - 3\n'
            '"last": {}\n'
        )
        self.assertEqual(format_yaml(value), expected)

    def test_ambiguous_keys_are_all_quoted(self):
        """YAML-looking booleans, nulls and numbers remain string keys."""
        value = {"yes": 1, "true": 2, "null": 3, "0xA": 4, "": 5}
        expected = (
            '"yes": 1\n"true": 2\n"null": 3\n'
            '"0xA": 4\n"": 5\n'
        )
        self.assertEqual(format_yaml(value), expected)

    def test_unicode_and_json_escaped_keys(self):
        """Safe Unicode remains literal and JSON-special chars are escaped."""
        value = {"a\"b\\c\n\t": 1, "ключ🍀": 2}
        expected = '"a\\"b\\\\c\\n\\t": 1\n"ключ🍀": 2\n'
        self.assertEqual(format_yaml(value), expected)

    def test_control_characters_escaped_by_json(self):
        """JSON escapes make ASCII control characters safe in YAML keys."""
        self.assertEqual(
            format_yaml({"\x00\x1b\b\f": 0}),
            '"\\u0000\\u001b\\b\\f": 0\n',
        )

    def test_whitespace_and_punctuation_in_keys(self):
        """Key punctuation and whitespace are preserved inside JSON quotes."""
        value = {" trailing ": 1, "a: b # c": 2, "-": 3}
        expected = '" trailing ": 1\n"a: b # c": 2\n"-": 3\n'
        self.assertEqual(format_yaml(value), expected)

    def test_simple_key_length_limit(self):
        """Keys up to 1024 JSON characters may use an implicit YAML key."""
        key = "a" * 1022
        self.assertEqual(format_yaml({key: 1}), '"' + key + '": 1\n')

    def test_long_mapping_key(self):
        """Long JSON keys use explicit block mapping key notation."""
        key = "a" * 1023
        self.assertEqual(format_yaml({key: 1}), '? "' + key + '"\n: 1\n')

    def test_long_nested_key_and_container_value(self):
        """Explicit keys and their container values indent correctly."""
        key = "x" * 2000
        value = {"outer": {key: [1, {}], "after": 2}}
        expected = (
            '"outer":\n  ? "' + key + '"\n  :\n'
            '    - 1\n    - {}\n  "after": 2\n'
        )
        self.assertEqual(format_yaml(value), expected)

    def test_long_escaped_key(self):
        """The limit is based on JSON spelling, not the original length."""
        key = "\n" * 512
        self.assertEqual(
            format_yaml({key: []}), '? "' + "\\n" * 512 + '"\n: []\n',
        )

    def test_preserves_insertion_order(self):
        """Mapping entries retain Python's insertion order."""
        self.assertEqual(
            format_yaml({"z": 1, "a": 2, "m": 3}),
            '"z": 1\n"a": 2\n"m": 3\n',
        )

    def test_reused_containers_are_not_cycles(self):
        """A shared subcontainer is emitted once at each occurrence."""
        shared = {"n": [7]}
        self.assertEqual(
            format_yaml([shared, shared]),
            '-\n  "n":\n    - 7\n-\n  "n":\n    - 7\n',
        )

    def test_deep_nesting_does_not_recurse(self):
        """A nesting depth above Python's default recursion limit works."""
        depth = 1200
        value = 7
        for unused in range(depth):
            value = [value]
        expected = "".join(
            " " * (2 * level) + "-\n" for level in range(depth - 1)
        )
        expected += " " * (2 * (depth - 1)) + "- 7\n"
        self.assertEqual(format_yaml(value), expected)

    def test_rejects_negative_numbers(self):
        """Negative integers are invalid at the root and inside containers."""
        for value in (-1, [-1], {"n": -1}):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    format_yaml(value)

    def test_rejects_unsupported_values(self):
        """Booleans, integer subclasses and unrelated types are rejected."""
        values = (True, False, IntegerSubclass(1), None, 1.0, "1", (), b"x")
        for value in values:
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    format_yaml(value)
                with self.assertRaises(ValueError):
                    format_yaml([value])

    def test_rejects_non_string_keys(self):
        """Mapping keys must be strings at every level."""
        for key in (0, True, None, ("a",)):
            with self.subTest(key=key):
                with self.assertRaises(ValueError):
                    format_yaml({"nested": [{key: 1}]})

    def test_rejects_list_cycle(self):
        """A self-referential list raises ValueError rather than hanging."""
        cycle = []
        cycle.append(cycle)
        with self.assertRaisesRegex(ValueError, "cyclic"):
            format_yaml(cycle)

    def test_rejects_mixed_cycle(self):
        """Cycles involving multiple container types are detected."""
        value = {"items": []}
        value["items"].append(value)
        with self.assertRaisesRegex(ValueError, "cyclic"):
            format_yaml(value)

    def test_rejects_unsafe_raw_key_characters(self):
        """JSON-quoted characters invalid or ambiguous in YAML are rejected."""
        for point in (0x7F, 0x85, 0x2028, 0xD800, 0xFFFE):
            with self.subTest(point=point):
                with self.assertRaisesRegex(ValueError, "unsafe"):
                    format_yaml({chr(point): 1})

    def test_large_power_of_ten(self):
        """A decimal with more than 4300 digits is formatted exactly."""
        power = 5000
        value = 10 ** power + 123
        expected = "1" + "0" * (power - 3) + "123\n"
        self.assertEqual(format_yaml(value), expected)

    def test_large_hex_input_by_independent_group_checks(self):
        """Verify every nine-digit group of an unrestricted hex integer."""
        value = int("f" * 5000, 16)
        output = format_yaml(value)
        self.assertTrue(output.endswith("\n"))
        decimal = output[:-1]
        self.assertGreater(len(decimal), 4300)
        self.assertRegex(decimal, r"^[1-9][0-9]*$")
        groups = []
        while decimal:
            groups.append(decimal[-9:])
            decimal = decimal[:-9]
        for chunk in groups[:-1]:
            self.assertEqual(len(chunk), 9)
        for index, chunk in enumerate(groups):
            expected = (value // (10 ** (9 * index))) % (10 ** 9)
            self.assertEqual(int(chunk), expected)

    @unittest.skipUnless(hasattr(sys, "set_int_max_str_digits"),
                         "Python does not expose an int conversion limit")
    def test_does_not_change_global_integer_limit(self):
        """Large conversions never change Python's process-wide setting."""
        before = sys.get_int_max_str_digits()
        with mock.patch.object(sys, "set_int_max_str_digits") as setter:
            self.assertEqual(format_yaml(10 ** 5000), "1" + "0" * 5000 + "\n")
            setter.assert_not_called()
        self.assertEqual(sys.get_int_max_str_digits(), before)

    @unittest.skipUnless(hasattr(sys, "set_int_max_str_digits"),
                         "Python does not expose an int conversion limit")
    def test_lower_limit_in_separate_process(self):
        """Large conversion works even with the minimum finite limit."""
        program = (
            "import sys\n"
            "from src.yaml_writer import format_yaml\n"
            "sys.set_int_max_str_digits(640)\n"
            "print(format_yaml(10 ** 1000), end='')\n"
            "print(sys.get_int_max_str_digits())\n"
        )
        result = subprocess.run(
            [sys.executable, "-c", program], check=True,
            capture_output=True, text=True,
            cwd=Path(__file__).resolve().parents[1],
        )
        self.assertEqual(result.stdout, "1" + "0" * 1000 + "\n640\n")


if __name__ == "__main__":
    unittest.main()
