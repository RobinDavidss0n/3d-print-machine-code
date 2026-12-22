"""What a preset is to these tools: its type and name, and which of its
fields are settings."""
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
