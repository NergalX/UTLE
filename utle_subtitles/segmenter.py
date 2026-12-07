"""Turn a finalized translation into complete, bounded subtitle cues."""

from unicodedata import category, east_asian_width


_CLOSING_MARKS = '\"\'”’»)]}'
_ABBREVIATIONS = {
    "a.m.", "dr.", "e.g.", "etc.", "i.e.", "jr.", "mr.", "mrs.",
    "ms.", "p.m.", "prof.", "sr.", "st.", "u.k.", "u.s.", "vs.",
}
_JOIN_TO_NEXT = {"a", "an", "at", "for", "from", "in", "of", "on", "the", "to", "with"}
_CLAUSE_START = {"and", "because", "but", "if", "or", "so", "when", "while", "yet"}


def _line_size(text):
    # Enforce the character limit and account for glyphs that occupy two columns.
    columns = sum(
        2 if east_asian_width(char) in {"F", "W"} else 1
        for char in text if category(char) not in {"Cf", "Me", "Mn"}
    )
    return max(len(text), columns)


def _split_token(token, line_width, max_characters):
    if len(token) <= max_characters and _line_size(token) <= line_width:
        return [token]

    parts = []
    part = ""
    for char in token:
        if len(part) == max_characters or _line_size(part + char) > line_width:
            if not part or _line_size(char) > line_width:
                raise ValueError("The configured subtitle width cannot fit a character")
            parts.append(part)
            part = ""
        part += char
    parts.append(part)
    return parts


def ends_sentence(word):
    ending = word.rstrip(_CLOSING_MARKS)
    if not ending.endswith((".", "!", "?", "…")):
        return False
    if ending.casefold() in _ABBREVIATIONS:
        return False
    # Initials and dotted acronyms often precede a name or noun.
    parts = ending[:-1].split(".")
    return not (ending.endswith(".") and all(len(part) == 1 and part.isalpha() for part in parts))


def _ends_clause(word):
    return word.rstrip(_CLOSING_MARKS).endswith((",", ";", ":", "—", "–"))


def _preferred_end(words, start, end):
    for boundary in range(end, start, -1):
        if ends_sentence(words[boundary - 1]):
            return boundary

    # A clause near capacity is preferable to leaving an almost empty cue.
    midpoint = start + (end - start) // 2
    for boundary in range(end, midpoint, -1):
        if _ends_clause(words[boundary - 1]) or words[boundary].casefold() in _CLAUSE_START:
            return boundary

    for boundary in range(end, max(start, end - 3), -1):
        if words[boundary - 1].casefold() not in _JOIN_TO_NEXT:
            return boundary
    return end


def _wrap(words, line_width):
    text = " ".join(words)
    if _line_size(text) <= line_width:
        return (text,)

    def score(boundary):
        first = _line_size(" ".join(words[:boundary]))
        second = _line_size(" ".join(words[boundary:]))
        penalty = 0
        if ends_sentence(words[boundary - 1]) or _ends_clause(words[boundary - 1]):
            penalty -= 8
        elif words[boundary].casefold() in _CLAUSE_START:
            penalty -= 4
        if words[boundary - 1].casefold() in _JOIN_TO_NEXT:
            penalty += 12
        return abs(first - second) + penalty, first

    allowed = (
        boundary for boundary in range(1, len(words))
        if _line_size(" ".join(words[:boundary])) <= line_width
        and _line_size(" ".join(words[boundary:])) <= line_width
    )
    boundary = min(allowed, key=score)
    return " ".join(words[:boundary]), " ".join(words[boundary:])


def split_cues(text: str, *, line_width: int, max_lines: int, max_characters: int) -> list[tuple[str, ...]]:
    """Split on natural boundaries when possible without dropping any text.

    Line breaks count as a space toward ``max_characters``. A token wider than
    the configured line is split only after all whitespace breaks are exhausted.
    """
    if line_width < 1 or max_characters < 1 or max_lines not in {1, 2}:
        raise ValueError("Subtitle capacity must be positive and allow one or two lines")

    words = [
        part for word in text.split()
        for part in _split_token(word, line_width, max_characters)
    ]
    cues = []
    start = 0
    while start < len(words):
        end = start
        line = ""
        line_count = 1
        characters = 0
        while end < len(words):
            word = words[end]
            characters += len(word) + (end > start)
            if characters > max_characters:
                break
            candidate = f"{line} {word}" if line else word
            if _line_size(candidate) > line_width:
                if line_count == max_lines:
                    break
                line_count += 1
                candidate = word
            line = candidate
            end += 1

        if end < len(words):
            end = _preferred_end(words, start, end)
        cues.append(_wrap(words[start:end], line_width))
        start = end
    return cues
