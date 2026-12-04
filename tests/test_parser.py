"""Модульные тесты публичного контракта и границ грамматики."""

from pathlib import Path
import sys
import unittest


sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from parser import ParseError, parse_text  # noqa: E402


class ParserTestCase(unittest.TestCase):
    """Общие проверки диагностик парсера."""

    def check_error(self, text, fragment, line=None, column=None):
        """Убедиться в типе, причине и при необходимости позиции ошибки."""
        with self.assertRaises(ParseError) as context:
            parse_text(text)
        error = context.exception
        self.assertIsInstance(error, ValueError)
        self.assertIn(fragment, str(error))
        self.assertIn("строка", str(error))
        self.assertIn("столбец", str(error))
        if line is not None:
            self.assertEqual(error.line, line)
        if column is not None:
            self.assertEqual(error.column, column)
        return error


class ValuesTest(ParserTestCase):
    """Тесты поддерживаемых значений и выбора реализации."""

    def test_hexadecimal_values(self):
        """Разрешены оба регистра префикса и любые hex-цифры."""
        examples = {
            "0x0": 0,
            "0X0": 0,
            "0xAbCdEf": 0xABCDEF,
            "0X001f": 31,
            "0xffffffffffffffffffff": 0xFFFFFFFFFFFFFFFFFFFF,
        }
        for text, expected in examples.items():
            with self.subTest(text=text):
                self.assertEqual(parse_text(text), expected)

    def test_large_integer(self):
        """Длина целого числа не ограничена машинным словом."""
        digits = "f" * 5000
        self.assertEqual(parse_text("0x" + digits), int(digits, 16))

    def test_empty_containers(self):
        """Пустые массивы и словари входят в выбранную грамматику."""
        self.assertEqual(parse_text("()"), [])
        self.assertEqual(parse_text("$[]"), {})
        self.assertEqual(parse_text("((), $[],)"), [[], {}])

    def test_trailing_comma(self):
        """Одна завершающая запятая допустима в непустых контейнерах."""
        self.assertEqual(parse_text("(0x1, 0X2,)"), [1, 2])
        self.assertEqual(parse_text("$[a:0x1,b:0x2,]"),
                         {"a": 1, "b": 2})

    def test_nested_containers(self):
        """Массивы и словари свободно вкладываются друг в друга."""
        source = "((0x1,), $[a: (0X2, $[b: 0x3])],)"
        self.assertEqual(parse_text(source), [[1], {"a": [2, {"b": 3}]}])

    def test_identifiers(self):
        """Все допустимые символы имён сохраняются в ключах."""
        source = "$[_:0x1, Ab_09:0x2, Z:0x3, a9:0x4]"
        expected = {"_": 1, "Ab_09": 2, "Z": 3, "a9": 4}
        self.assertEqual(parse_text(source), expected)

    def test_whitespace_between_tokens(self):
        """Пробелы, табуляции и переводы строк допустимы между токенами."""
        source = " \t$ \n [ a \r\n : ( 0x1 , 0x2 , ) , ] \n"
        self.assertEqual(parse_text(source), {"a": [1, 2]})

    def test_whitespace_inside_reference(self):
        """Символы ссылки являются отдельными лексемами."""
        source = "0x2 -> x; # \n { \t x \n }"
        self.assertEqual(parse_text(source), 2)

    def test_bom_at_start(self):
        """Только самый первый BOM игнорируется."""
        self.assertEqual(parse_text("\ufeff0xAb"), 171)
        self.assertEqual(parse_text("\ufeff  \n$[]"), {})

    def test_long_nesting_without_recursion(self):
        """Глубокий разбор не зависит от лимита рекурсии интерпретатора."""
        depth = 2500
        result = parse_text("(" * depth + "0x2" + ")" * depth)
        for _ in range(depth):
            self.assertIsInstance(result, list)
            self.assertEqual(len(result), 1)
            result = result[0]
        self.assertEqual(result, 2)


class ConstantsTest(ParserTestCase):
    """Тесты порядка объявления и семантики подстановок."""

    def test_simple_and_chained_constants(self):
        """Разрешены ссылки на ранее объявленные значения."""
        source = "0xa -> a; #{a} -> b; (#{b}, #{a})"
        self.assertEqual(parse_text(source), [10, 10])

    def test_nested_constants(self):
        """Константы могут содержать ссылки в глубине контейнеров."""
        source = "0x2 -> n; $[a: (#{n}, $[b: #{n}])] -> c; #{c}"
        self.assertEqual(parse_text(source), {"a": [2, {"b": 2}]})

    def test_independent_copies(self):
        """Разные подстановки не делят изменяемые вложенные контейнеры."""
        source = "$[a:(0x1,$[x:()])] -> c; (#{c},#{c})"
        result = parse_text(source)
        self.assertIsNot(result[0], result[1])
        self.assertIsNot(result[0]["a"], result[1]["a"])
        self.assertIsNot(result[0]["a"][1], result[1]["a"][1])
        result[0]["a"].append(2)
        self.assertEqual(result[1], {"a": [1, {"x": []}]})

    def test_deep_constant_copy(self):
        """Глубокие константы копируются без рекурсии."""
        depth = 1500
        value = "(" * depth + "$[x:0x1]" + ")" * depth
        result = parse_text(value + " -> a; (#{a}, #{a})")
        left, right = result
        for _ in range(depth):
            self.assertIsNot(left, right)
            left, right = left[0], right[0]
        self.assertIsNot(left, right)
        self.assertEqual(left, {"x": 1})
        self.assertEqual(right, {"x": 1})

    def test_unknown_and_forward_references(self):
        """Неизвестные, прямые и циклические ссылки недопустимы."""
        cases = ("#{missing}", "#{b} -> a; 0x1 -> b; #{a}",
                 "#{a} -> a; #{a}", "0x1 -> a; (#{a}, #{missing})")
        for source in cases:
            with self.subTest(source=source):
                self.check_error(source, "неизвестная константа")

    def test_duplicate_constants(self):
        """Повторное объявление запрещено даже с другим значением."""
        source = "0x1 -> x;\n0x2 -> x; #{x}"
        self.check_error(source, "повторная константа", 2, 8)

    def test_case_sensitive_constants(self):
        """Имена констант чувствительны к регистру."""
        source = "0x1 -> x; 0x2 -> X; (#{x},#{X})"
        self.assertEqual(parse_text(source), [1, 2])
        self.check_error("0x1 -> x; #{X}", "неизвестная константа")


class InvalidSyntaxTest(ParserTestCase):
    """Ошибки лексического и синтаксического анализа."""

    def test_invalid_numbers(self):
        """Проверить границы hex-литералов и запрет десятичной записи."""
        cases = ("0x", "0X", "0xg", "0X-1", "123", "0", "00x1",
                 "0x1z", "0xffZ", "0x1_name", "0x12x34", "0b10")
        for source in cases:
            with self.subTest(source=source):
                self.check_error(source, "hex")

    def test_invalid_characters(self):
        """Неизвестные символы, строки и комментарии не игнорируются."""
        cases = ("@", "\"hello\"", "'a'", "// text\n0x1", "0x1 + 0x2",
                 "$[ключ:0x1]", "0x1 # comment", "0x1 \ufeff")
        for source in cases:
            with self.subTest(source=source):
                with self.assertRaises(ParseError):
                    parse_text(source)

    def test_bom_not_at_start(self):
        """BOM после пробела, после BOM или в середине текста — ошибка."""
        for source in (" \ufeff0x1", "\ufeff\ufeff0x1", "0x1\ufeff"):
            with self.subTest(source=source):
                self.check_error(source, "недопустимый символ")

    def test_unclosed_and_mismatched_delimiters(self):
        """Незакрытые и несовпадающие скобки не принимаются."""
        cases = ("(", "(0x1", "(0x1]", "(0x1,", "$[", "$[a:0x1",
                 "$[a:0x1)", "$[a:0x1,", "() ]", "$[] )")
        for source in cases:
            with self.subTest(source=source):
                with self.assertRaises(ParseError):
                    parse_text(source)

    def test_bad_references(self):
        """Проверить все части конструкции ссылки, включая EOF."""
        cases = ("#", "#{", "#{x", "#x}", "#{}", "#{0x1}",
                 "#{x y}", "#{x]", "#{x}}")
        for source in cases:
            with self.subTest(source=source):
                with self.assertRaises(ParseError):
                    parse_text(source)

    def test_bad_separators(self):
        """Проверить отсутствие и повторение разделителей."""
        cases = ("(,)", "(0x1 0x2)", "(0x1,,0x2)", "(0x1,,)",
                 "$[,]", "$[a 0x1]", "$[a:]", "$[a:0x1 b:0x2]",
                 "$[a:0x1,,]", "$[a:0x1,:]", "$[a:0x1;]")
        for source in cases:
            with self.subTest(source=source):
                with self.assertRaises(ParseError):
                    parse_text(source)

    def test_duplicate_dictionary_keys(self):
        """Дубликаты запрещены на каждом уровне словаря."""
        cases = ("$[a:0x1,a:0x2]", "$[a:0x1,a:0x1]",
                 "$[x:$[a:0x1,a:0x2]]")
        for source in cases:
            with self.subTest(source=source):
                self.check_error(source, "повторный ключ словаря")
        self.assertEqual(parse_text("$[a:0x1,b:$[a:0x2]]"),
                         {"a": 1, "b": {"a": 2}})

    def test_empty_or_declarations_only(self):
        """Пустой файл и программа без итогового значения недопустимы."""
        for source in ("", " \n\t", "\ufeff", "0x1 -> x;",
                       "0x1 -> x; #{x} -> y;"):
            with self.subTest(source=source):
                self.check_error(source, "отсутствует итоговое значение")

    def test_extra_text(self):
        """После финального значения запрещён любой следующий токен."""
        cases = ("0x1 0x2", "0x1;", "() $[]", "0x1 x", "0x1 -> x; 0x2,")
        for source in cases:
            with self.subTest(source=source):
                self.check_error(source, "лишний текст")

    def test_bad_declarations(self):
        """Проверить имя и обязательную точку с запятой объявления."""
        cases = ("-> x; 0x1", "0x1 ->", "0x1 -> ; 0x2",
                 "0x1 -> 0x2; 0x3", "0x1 -> x", "0x1 -> x 0x2",
                 "0x1 - > x; 0x2", "0x1 -> x;; 0x2")
        for source in cases:
            with self.subTest(source=source):
                with self.assertRaises(ParseError):
                    parse_text(source)

    def test_invalid_values_and_keys(self):
        """Голые имена, неверные ключи и неподдерживаемые скобки запрещены."""
        cases = ("name", "[0x1]", "{a:0x1}", "$[0x1:0x2]",
                 "$[:0x1]", "$[a:word]", "-0x1", "+0x1")
        for source in cases:
            with self.subTest(source=source):
                with self.assertRaises(ParseError):
                    parse_text(source)


class PositionTest(ParserTestCase):
    """Точное определение места ошибки в исходном тексте."""

    def test_lf_position(self):
        """Позиции считаются с единицы после обычного перевода строки."""
        self.check_error("\n  @", "недопустимый символ", 2, 3)

    def test_crlf_and_cr_positions(self):
        """CRLF считается одним переводом строки, CR — отдельным."""
        self.check_error("\r\n \t0x1\r\n   @", "недопустимый символ", 3, 4)
        self.check_error("\r  @", "недопустимый символ", 2, 3)

    def test_bom_does_not_shift_first_column(self):
        """Начальный BOM не входит в координаты видимого текста."""
        self.check_error("\ufeff@", "недопустимый символ", 1, 1)
        self.check_error("\ufeff\n 0xz", "hex", 2, 2)

    def test_eof_position(self):
        """EOF указывает на позицию непосредственно после текста."""
        self.check_error("(\n 0x1", "ожидались", 2, 5)
        self.check_error("0x1 -> x;\n", "отсутствует", 2, 1)

    def test_unknown_reference_position(self):
        """Для неизвестной константы указывается позиция её имени."""
        self.check_error("(0x1,\n #{nope})", "неизвестная", 2, 4)

    def test_duplicate_key_position(self):
        """Для повторного ключа указывается второе вхождение."""
        self.check_error("$[a:0x1,\n a:0x2]", "повторный ключ", 2, 2)


if __name__ == "__main__":
    unittest.main()
