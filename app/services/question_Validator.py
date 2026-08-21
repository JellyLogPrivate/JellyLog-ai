import re

_BANNED_WORDS = ("어땠어", "무슨 일", "지냈어", "안녕", "어떠셨")
_ALLOWED_CHARS_PATTERN = re.compile(r"^[가-힣A-Za-z0-9\s,?]+$")
_WHITESPACE_PATTERN = re.compile(r'\s+')
_HANGUL_PATTERN = re.compile(r'[가-힣]')


class QuestionValidator:
    def clean_by_rules(self, text: str) -> str | None:
        first_line = text.split("\n", maxsplit=1)[0].strip().strip(' "\'')
        first_line = _WHITESPACE_PATTERN.sub(' ', first_line)

        if not _ALLOWED_CHARS_PATTERN.fullmatch(first_line):
            return None
        if len(_HANGUL_PATTERN.findall(first_line)) < 5:
            return None
        if len(first_line) > 110:
            return None
        if not first_line.endswith("?") or first_line.count("?") != 1:
            return None
        if len(first_line) < 8 or "!" in first_line:
            return None
        if any(word in first_line for word in _BANNED_WORDS):
            return None

        return first_line


question_validator = QuestionValidator()
