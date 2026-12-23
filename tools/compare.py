"""Comparing a preset between the account, orca-gui's files and git.

The account keeps every value as one text, and git holds that text. Orca's
files hold lists and unescaped text. So a value from a file is first put in
the account's form, which is also the form shown.

The account writes out some values that are equal to the parent's, which
Orca's files leave out. So a value that isn't set counts as the inherited one.
"""
import difflib
import json
import re
from dataclasses import dataclass

from inheritance import ABOUT_ITSELF, has_inherited_nozzle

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
    preset. The dicts have the places in the order of PLACES."""
    field: str
    texts: dict  # place -> the value there in the account's form, inherited or not; None when it isn't known
    shown: dict  # place -> how the value there is told
    left_out: set  # the places where the preset itself doesn't set the field
    problems: set  # why inherited values are unknown


def differences(settings, parents):
    """settings: place -> the preset's settings there, for each place that
    has the preset. parents: place -> the Parent it inherits from there, or
    None."""
    found = []
    for field in sorted({field for own in settings.values() for field in own}):
        difference = _compared(field, settings, parents)
        if len(set(difference.texts.values())) > 1:
            found.append(difference)
    return found


def _compared(field, settings, parents):
    filled = {place: parents[place].fill(field, own[field]) if parents[place] else own[field]
              for place, own in settings.items() if field in own}
    own_texts = {place: _plain_text(value) for place, value in filled.items()}
    if ORCA_GUI in filled:
        others = [text for place, text in own_texts.items() if place != ORCA_GUI]
        own_texts[ORCA_GUI] = _account_form(filled[ORCA_GUI], others)
    result = Difference(field, {}, {}, set(settings) - set(filled), set())
    for place in PLACES:
        if place not in settings:
            continue
        if place in filled:
            text = own_texts[place]
            note, problem = _nil_note(field, settings[place][field], filled[place], parents[place])
            shown = _shown(text) + note
        else:
            text, shown, problem = _left_out(field, parents[place], own_texts.values())
        result.texts[place], result.shown[place] = text, shown
        if problem:
            result.problems.add(problem)
    return result


def _left_out(field, parent, others):
    """The text a value that isn't set amounts to, how it is told, and why
    it is unknown when a parent couldn't be read."""
    if parent is None or field in ABOUT_ITSELF:
        return None, "not set", None
    forms = parent.forms(field)
    if forms is None:
        return None, f"not set (inherits {_unknown(parent)})", parent.problem
    texts = [_account_form(form, others) for form in forms]
    text = next((text for text in texts if text in others), texts[0])
    return text, f"not set (inherits {_shown(text)})", None


def _nil_note(field, saved, filled, parent):
    """What to add to a value saved with nil for a nozzle that inherits its
    value, and why that is unknown when a parent couldn't be read."""
    if parent is None or not has_inherited_nozzle(field, saved):
        return "", None
    if filled != saved:
        return f" (saved as {_account_form(saved, [])}, where nil is the inherited value)", None
    return f" (nil inherits {_unknown(parent)})", parent.problem


def _unknown(parent):
    return "an unknown value" if parent.problem else "Orca's own default, which is unknown"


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
    lines that every place sets only the lines that differ."""
    in_places = {place: text for place, text in difference.texts.items() if text is not None}
    several_lines = any(LINE_BREAK in text for text in in_places.values())
    lines = []
    if not several_lines or difference.left_out:
        lines.append(difference.field)
        lines += [f"  {place}: {shown}" for place, shown in difference.shown.items()]
    if several_lines:
        (first, first_text), *rest = in_places.items()
        for place, text in rest:
            if text != first_text:
                lines.append(f"{difference.field}, {place} against {IN_A_SENTENCE[first]}")
                lines += [f"  {line}" for line in _changed_lines(first_text, text)]
    return lines


def _shown(text):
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
