"""What a preset is to these tools: its type and name, the names of test
copies, and which of its fields are settings."""
import json
import re
from dataclasses import dataclass, field

PRESET_TYPES = ("printer", "filament", "process")

# Fields that change on every sync or re-save without a setting changing.
VOLATILE_PRESET_FIELDS = frozenset(
    {"setting_id", "base_id", "version", "update_time", "updated_time", "user_id", "is_custom"})
# Field names that look like credentials. The print_host / printhost_*
# fields are Orca's network-printer upload settings (address, user,
# password, API key); none of them is a print setting.
SECRET_FIELD = re.compile(
    r"api_?key|password|passwd|secret|token|access_?code|credential|cookie|auth|^print_?host", re.I)

# The field in each type of preset that repeats its name.
NAME_FIELDS = {"printer": "printer_settings_id", "filament": "filament_settings_id", "process": "print_settings_id"}

TEST_COPY_NAME = re.compile(r"TEST [0-9]{4}-[0-9]{2}-[0-9]{2}-[0-9]+ .")


@dataclass
class Preset:
    kind: str  # one of PRESET_TYPES
    name: str
    settings: dict  # without the volatile and the secret-looking fields
    secret_fields: list = field(default_factory=list)  # names of those left out

    @classmethod
    def from_content(cls, kind, name, content):
        return cls(kind, name, *settings_of(content, VOLATILE_PRESET_FIELDS))


def settings_of(content, left_out):
    """content without the fields in left_out and the secret-looking ones,
    and the names of the secret-looking ones."""
    return strip_secrets({k: v for k, v in content.items() if k not in left_out})


def strip_secrets(content, prefix=""):
    """Return content without secret-looking fields (also in nested
    objects), and the dotted names of the fields left out, sorted."""
    clean, stripped = {}, []
    for key, value in content.items():
        if SECRET_FIELD.search(key):
            stripped.append(prefix + key)
        elif isinstance(value, dict):
            clean[key], inner = strip_secrets(value, f"{prefix}{key}.")
            stripped.extend(inner)
        else:
            clean[key] = value
    return clean, sorted(stripped)


def parse_object(data):
    """The JSON object in a preset file's bytes, or None when it holds
    anything else."""
    try:
        content = json.loads(data)
    except ValueError:  # not JSON, or not UTF-8
        return None
    return content if isinstance(content, dict) else None


def preset_name(content, file):
    """The name of the preset in one of the repo's files. The file's own name
    can differ, since not every character may be in one; it stands in when
    content (a dict, or None for a broken file) holds no name."""
    name = content.get("name") if content else None
    return name if isinstance(name, str) else file.stem


def in_order(kind, name):
    """Sort key: printers, then filaments, then processes, each by name."""
    return PRESET_TYPES.index(kind), name


def is_test_copy(name):
    return TEST_COPY_NAME.match(name) is not None


def test_copy_name(day, number, name):
    return f"TEST {day.isoformat()}-{number} {name}"


def test_copy_numbers(day, text):
    """The numbers of that day's test copies whose names are in text."""
    return {int(number) for number in re.findall(rf"TEST {day.isoformat()}-([0-9]+)", text)}
