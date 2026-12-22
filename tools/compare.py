"""Comparing a preset between the account, orca-gui's files and git.

The account keeps every value as one text, and git holds that text. Orca's
files hold lists and unescaped text. So a value from a file is first put in
the account's form, which is also the form shown.
"""
import difflib
import json
import re
from dataclasses import dataclass

ACCOUNT, ORCA_GUI, GIT = "account", "orca-gui", "presets/current"
PLACES = (ACCOUNT, ORCA_GUI, GIT)
IN_A_SENTENCE = {ACCOUNT: "the account", ORCA_GUI: ORCA_GUI, GIT: GIT}

LINE_BREAK = "\\n"  # a backslash and an n, as the account writes one
# An actual line break, or one escaped once or twice: a file Orca saved holds
# the first, one made from the account's text the second, which is escaped
# again when it is put in the account's form.
ANY_LINE_BREAK = re.compile(r"\n|\\{1,2}n")

NUMBER = re.compile(r"nil|-?[0-9.]+%?(x-?[0-9.]+)?")
QUOTED_WHEN_IN_A_LIST = re.compile(r'[ \t;\\"\r\n]')
NEVER_IN_A_COMMA_LIST = re.compile(r'[,;\\"\r\n]')


@dataclass
class Difference:
    """A field whose value isn't the same in every place that has the
    preset. texts: place -> the value in the account's form, or None where
    the field isn't set, in the order of PLACES."""
    field: str
    texts: dict


def differences(settings):
    """settings: place -> the preset's settings there, for each place that
    has the preset."""
    found = []
    for field in sorted(set().union(*settings.values())):
        texts = {place: _plain_text(settings[place][field]) if field in settings[place] else None
                 for place in PLACES if place in settings}
        if texts.get(ORCA_GUI) is not None:
            others = [text for place, text in texts.items() if place != ORCA_GUI and text is not None]
            texts[ORCA_GUI] = _account_form(settings[ORCA_GUI][field], others)
        if len(set(texts.values())) > 1:
            found.append(Difference(field, texts))
    return found


def _plain_text(value):
    text = value if isinstance(value, str) else json.dumps(value, sort_keys=True, ensure_ascii=False)
    return ANY_LINE_BREAK.sub(lambda _: LINE_BREAK, text)


def _account_form(value, others):
    """The text the account would hold for a value in one of Orca's files.

    The file doesn't say how: a list becomes 245,245 for numbers and named
    choices but "a b";c for texts, and a text may have been put into the
    file escaped already. So a form that one of the others (the same field
    elsewhere) has is taken for the right one. That can't tell a list of two
    names from one name with a comma in it, a,b."""
    forms = [_plain_text(form) for form in _possible_forms(value, others)]
    return next((form for form in forms if form in others), forms[0])


def _possible_forms(value, others):
    """The forms value can have in the account, the likeliest first."""
    if isinstance(value, str):
        return [_escape(value), value]
    if not isinstance(value, list):
        return [value]
    items = [item if isinstance(item, str) else json.dumps(item) for item in value]
    texts = ";".join(_list_item(item, alone=len(items) == 1) for item in items)
    if any(NEVER_IN_A_COMMA_LIST.search(item) for item in items) or items == [""]:  # "" is no items at all
        return [texts]
    commas = ",".join(items)
    if all(NUMBER.fullmatch(item) for item in items) or any("," in other and not re.search('[;"]', other)
                                                            for other in others):
        return [commas, texts]
    return [texts, commas]


def _escape(text):
    return (text.replace("\\", "\\\\").replace('"', '\\"')
            .replace("\r", "\\r").replace("\n", "\\n"))


def _list_item(text, alone):
    if QUOTED_WHEN_IN_A_LIST.search(text) or (alone and not text):
        return f'"{_escape(text)}"'
    return text


def difference_lines(difference):
    """How a difference is shown: each place's value, or for text of several
    lines only the lines that differ."""
    texts = difference.texts
    in_places = {place: text for place, text in texts.items() if text is not None}
    several_lines = any(LINE_BREAK in text for text in in_places.values())
    lines = []
    if not several_lines or len(in_places) < len(texts):
        lines.append(difference.field)
        lines += [f"  {place}: {_shown(text)}" for place, text in texts.items()]
    if several_lines:
        (first, first_text), *rest = in_places.items()
        for place, text in rest:
            if text != first_text:
                lines.append(f"{difference.field}, {place} against {IN_A_SENTENCE[first]}")
                lines += [f"  {line}" for line in _changed_lines(first_text, text)]
    return lines


def _shown(text):
    if text is None:
        return "not set"
    if LINE_BREAK in text:
        return f"{len(text.split(LINE_BREAK))} lines"
    # What would look the same as another value gets a note
    if text == '""':
        return '"" (a list of one empty text)'
    if text != text.strip():
        return f"{text} ({len(text)} characters)"
    return text or '""'


def _changed_lines(old, new):
    diff = difflib.unified_diff(old.split(LINE_BREAK), new.split(LINE_BREAK), n=0, lineterm="")
    return [line for line in list(diff)[2:] if not line.startswith("@@")]
