"""What a preset takes over from the preset it inherits from.

Orca saves a preset as its differences to its parent, so a value that is
left out is the parent's. Its parent is one of Orca's built-in presets, or
one of the user's own that has one further up.
"""
from dataclasses import dataclass, field

from orca_fields import EXTRUDER_IDS, FILAMENT_OVERRIDES, NOZZLE_TYPES, PER_NOZZLE
from presets import NAME_FIELDS

# What a preset says of itself, which no other preset takes over. The nozzle
# types are among it, since Orca reads a file's values by the list in that
# same file, and only the first value when it has none.
ABOUT_ITSELF = frozenset({"name", "inherits", "include", "instantiation", "description", "renamed_from",
                          *NAME_FIELDS.values(), *NOZZLE_TYPES.values(), *EXTRUDER_IDS.values()})

NIL = "nil"


@dataclass
class BuiltInPresets:
    """Orca's own presets, by (type, name)."""
    settings: dict = field(default_factory=dict)  # what each sets, with all it inherits
    problems: dict = field(default_factory=dict)  # why another one is unknown
    version_notes: list = field(default_factory=list)  # where they may not be the ones orca-gui has


@dataclass
class Parent:
    """What a preset inherits, from all of its parents together."""
    kind: str
    settings: dict
    problem: str | None  # why the values not in settings are unknown; None when no preset sets them

    def forms(self, name):
        """The value of the field called name, in each form it can be
        written in: one value of a field that has one per nozzle stands for
        every nozzle. None when it is unknown."""
        if name in self.settings:
            value = self.settings[name]
        elif name in FILAMENT_OVERRIDES and self.problem is None:
            value = [NIL]
        else:
            return None
        nozzles = self.settings.get(NOZZLE_TYPES[self.kind])
        if (name in PER_NOZZLE[self.kind] and isinstance(value, list) and len(value) == 1
                and isinstance(nozzles, list) and len(nozzles) > 1):
            return [value, value * len(nozzles)]
        return [value]

    def fill(self, name, value):
        """value with the inherited one for each nozzle that has a nil, as
        far as it is known."""
        if not has_inherited_nozzle(name, value):
            return value
        items = _items(value)
        for form in self.forms(name) or []:
            inherited = _items(form)
            if len(inherited) == len(items):
                filled = [new if item == NIL else item for item, new in zip(items, inherited)]
                return filled if isinstance(value, list) else ",".join(filled)
        return value


def has_inherited_nozzle(name, value):
    return name not in FILAMENT_OVERRIDES and NIL in _items(value)


def _items(value):
    """The values for each nozzle, from a list or the account's text."""
    if isinstance(value, str):
        return value.split(",")
    return value if isinstance(value, list) else []


def ancestors(kind, name, presets):
    """The settings of the user's own presets that a preset inherits from,
    the nearest first, and the name of the built-in one above them (None
    without one). presets: (type, name) -> Preset, where it is itself."""
    own, seen = [], {name}
    parent = presets[kind, name].settings.get("inherits")
    # Orca has one preset per name, so a parent of the preset's own name can
    # only be a built-in one
    while parent and parent not in seen and (kind, parent) in presets:
        seen.add(parent)
        own.append(presets[kind, parent].settings)
        parent = own[-1].get("inherits")
    return own, parent or None


def parent_of(kind, name, presets, built_in):
    """The Parent of a preset, or None when it inherits from none."""
    own, root = ancestors(kind, name, presets)
    if not own and root is None:
        return None
    parent = Parent(kind, built_in.settings.get((kind, root), {}), built_in.problems.get((kind, root)))
    for settings in reversed(own):
        filled = {field: parent.fill(field, value) for field, value in settings.items()}
        parent = Parent(kind, {**parent.settings, **filled}, parent.problem)
    return parent
