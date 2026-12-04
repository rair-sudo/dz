"""Разбор учебного конфигурационного языка.

Программа содержит объявления констант, а затем ровно одно значение.
Пустые массивы и словари, а также завершающая запятая разрешены.
Константы доступны только после объявления; при подстановке контейнеры
копируются. Начальный UTF-8 BOM игнорируется, остальные BOM запрещены.
Строки, комментарии, десятичные числа и ссылки вперёд не поддерживаются.
Ошибки сообщаются вызывающему коду как ParseError с позицией в исходнике.
"""

from dataclasses import dataclass
import re


NAME_PATTERN = re.compile(r"[_a-zA-Z][_a-zA-Z0-9]*")
NUMBER_PATTERN = re.compile(r"0[xX][0-9a-fA-F]+")
NAME_CHARS = "_abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
DIGITS = "0123456789"
PUNCTUATION = "()$[]#{}:,;"
LINE_SEPARATORS = "\r\n\v\f\x1c\x1d\x1e\x85\u2028\u2029"


class ParseError(ValueError):
    """Синтаксическая или семантическая ошибка с позицией в исходнике."""

    def __init__(self, message: str, line: int, column: int) -> None:
        """Сохранить причину и позицию ошибки, считая строки с единицы."""
        self.line = line
        self.column = column
        self.message = message
        super().__init__(f"строка {line}, столбец {column}: {message}")


@dataclass(frozen=True)
class Token:
    """Лексема и позиция её первого символа."""

    kind: str
    text: str
    line: int
    column: int


@dataclass
class Frame:
    """Незавершённый массив или словарь в стеке разбора."""

    value: object
    closer: str
    key: str | None = None


class Lexer:
    """Лексер с последовательным чтением символов и учётом позиций."""

    def __init__(self, text: str) -> None:
        """Подготовить лексер для текста без начального BOM."""
        self.text = text
        self.offset = 0
        self.line = 1
        self.column = 1
        self.previous_cr = False

    def _advance(self, count: int) -> None:
        """Прочитать символы и обновить позицию, учитывая CRLF."""
        for char in self.text[self.offset:self.offset + count]:
            self.offset += 1
            if char in LINE_SEPARATORS:
                if char != "\n" or not self.previous_cr:
                    self.line += 1
                self.column = 1
            else:
                self.column += 1
            self.previous_cr = char == "\r"

    def _skip_space(self) -> None:
        """Пропустить пробельные символы между лексемами."""
        while self.offset < len(self.text):
            if not self.text[self.offset].isspace():
                return
            self._advance(1)

    def _number(self) -> Token:
        """Прочитать шестнадцатеричное число целиком или сообщить ошибку."""
        line, column = self.line, self.column
        match = NUMBER_PATTERN.match(self.text, self.offset)
        if match is None:
            raise ParseError("ожидалось число вида 0x с hex-цифрами",
                             line, column)
        end = match.end()
        if end < len(self.text) and self.text[end] in NAME_CHARS:
            raise ParseError("недопустимый символ в hex-числе", line, column)
        text = match.group()
        self._advance(len(text))
        return Token("NUMBER", text, line, column)

    def _name(self) -> Token:
        """Прочитать ASCII-идентификатор."""
        line, column = self.line, self.column
        match = NAME_PATTERN.match(self.text, self.offset)
        text = match.group()
        self._advance(len(text))
        return Token("NAME", text, line, column)

    def next_token(self) -> Token:
        """Вернуть следующую лексему либо сообщить о неверном символе."""
        self._skip_space()
        line, column = self.line, self.column
        if self.offset == len(self.text):
            return Token("EOF", "", line, column)
        char = self.text[self.offset]
        if char in DIGITS:
            return self._number()
        if NAME_PATTERN.match(self.text, self.offset):
            return self._name()
        if self.text.startswith("->", self.offset):
            self._advance(2)
            return Token("->", "->", line, column)
        if char in PUNCTUATION:
            self._advance(1)
            return Token(char, char, line, column)
        raise ParseError(f"недопустимый символ {char!r}", line, column)


def _empty_copy(value: object) -> object:
    """Создать пустой контейнер нужного типа либо вернуть само число."""
    if isinstance(value, list):
        return []
    if isinstance(value, dict):
        return {}
    return value


def _copy_value(value: object) -> object:
    """Скопировать все контейнеры значения без рекурсивных вызовов."""
    result = _empty_copy(value)
    pending = [(value, result)]
    while pending:
        source, target = pending.pop()
        if isinstance(source, list):
            children = enumerate(source)
        elif isinstance(source, dict):
            children = source.items()
        else:
            continue
        for key, item in children:
            copied = _empty_copy(item)
            if isinstance(target, list):
                target.append(copied)
            else:
                target[key] = copied
            if isinstance(item, (list, dict)):
                pending.append((item, copied))
    return result


class Parser:
    """Итеративный разбор значений и объявлений констант."""

    def __init__(self, text: str) -> None:
        """Создать парсер с пустой таблицей констант."""
        self.lexer = Lexer(text)
        self.current = self.lexer.next_token()
        self.constants: dict[str, object] = {}

    def _error(self, message: str) -> None:
        """Выдать ошибку в позиции текущей лексемы."""
        raise ParseError(message, self.current.line, self.current.column)

    def _take(self, kind: str) -> Token:
        """Потребовать и прочитать лексему заданного вида."""
        if self.current.kind != kind:
            actual = self.current.text or "конец файла"
            self._error(f"ожидалось {kind!r}, получено {actual!r}")
        token = self.current
        self.current = self.lexer.next_token()
        return token

    def _reference(self) -> object:
        """Прочитать ссылку и вернуть независимую копию константы."""
        self._take("#")
        self._take("{")
        name = self._take("NAME")
        self._take("}")
        if name.text not in self.constants:
            raise ParseError(f"неизвестная константа {name.text!r}",
                             name.line, name.column)
        return _copy_value(self.constants[name.text])

    def _key(self, frame: Frame) -> None:
        """Прочитать ключ словаря и проверить отсутствие дубликата."""
        key = self._take("NAME")
        if key.text in frame.value:
            raise ParseError(f"повторный ключ словаря {key.text!r}",
                             key.line, key.column)
        self._take(":")
        frame.key = key.text

    def _container(self, frames: list[Frame]) -> object:
        """Начать массив или словарь и обработать пустой контейнер."""
        if self.current.kind == "(":
            self._take("(")
            frame = Frame([], ")")
        else:
            self._take("$")
            self._take("[")
            frame = Frame({}, "]")
        if self.current.kind == frame.closer:
            self._take(frame.closer)
            return frame.value
        if frame.closer == "]":
            self._key(frame)
        frames.append(frame)
        return None

    def _atom(self, frames: list[Frame]) -> object:
        """Прочитать атом либо добавить в стек открытый контейнер."""
        kind = self.current.kind
        if kind == "NUMBER":
            return int(self._take("NUMBER").text, 16)
        if kind == "#":
            return self._reference()
        if kind in ("(", "$"):
            return self._container(frames)
        self._error("ожидалось значение: число, массив, словарь или ссылка")

    def _place(self, frames: list[Frame], value: object) -> object:
        """Поместить значение в контейнер и обработать разделитель."""
        frame = frames[-1]
        if isinstance(frame.value, list):
            frame.value.append(value)
        else:
            frame.value[frame.key] = value
        if self.current.kind == ",":
            self._take(",")
            if self.current.kind != frame.closer:
                if frame.closer == "]":
                    self._key(frame)
                return None
        elif self.current.kind != frame.closer:
            self._error(f"ожидались ',' или {frame.closer!r}")
        self._take(frame.closer)
        frames.pop()
        return frame.value

    def _value(self) -> object:
        """Прочитать одно значение, используя стек вместо рекурсии."""
        frames: list[Frame] = []
        value = None
        while True:
            if value is None:
                value = self._atom(frames)
            if value is None:
                continue
            if not frames:
                return value
            value = self._place(frames, value)

    def parse(self) -> object:
        """Разобрать все объявления и ровно одно итоговое значение."""
        while True:
            if self.current.kind == "EOF":
                self._error("отсутствует итоговое значение")
            value = self._value()
            if self.current.kind != "->":
                if self.current.kind != "EOF":
                    self._error("лишний текст после итогового значения")
                return value
            self._take("->")
            name = self._take("NAME")
            if name.text in self.constants:
                raise ParseError(f"повторная константа {name.text!r}",
                                 name.line, name.column)
            self._take(";")
            self.constants[name.text] = value


def parse_text(text: str) -> object:
    """Вернуть int, list или dict; при ошибке бросить ParseError."""
    if text.startswith("\ufeff"):
        text = text[1:]
    return Parser(text).parse()
