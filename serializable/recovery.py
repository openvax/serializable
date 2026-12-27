"""Explicit, data-only recovery of path records written without a value."""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import PurePath
from typing import Any

from .helpers import (
    _PATH_KINDS,
    SERIALIZED_DICTIONARY_KEYS_FIELD,
    PathRecord,
    serialized_dictionary_keys,
    to_serializable_repr,
    unique_json_fields,
)


def repair_json_paths(
    data: str | bytes, replacements: Mapping[tuple[str | int, ...], PurePath]
) -> str:
    """Replace incomplete legacy path records using independently known values.

    Parameters
    ----------
    data : str or bytes
        Original JSON. No named classes or functions are imported or constructed.
    replacements : mapping
        Map each location in the encoded JSON to a path of the recorded type.
        Use field names for objects, integer offsets for arrays, and an empty
        tuple for the root. Encoded dictionary keys are addressed through
        ``("__serialized_keys__", index)``.

    Returns
    -------
    str
        Repaired JSON. The input is never overwritten. An absent, extra or
        wrong-kind replacement raises ValueError. Passing an empty mapping
        reports the locations of all missing paths in the error.
    """
    missing = []
    unused = set(replacements)

    def visit(value: Any, location: tuple[str | int, ...]) -> Any:
        if isinstance(value, list):
            return [visit(item, (*location, i)) for i, item in enumerate(value)]
        if not isinstance(value, dict):
            return value

        tag = value.get("__class__")
        if (
            value.keys() == {"__class__"}
            and isinstance(tag, dict)
            and tag.keys() == {"__module__", "__name__"}
            and tag["__module__"] in ("pathlib", "pathlib._local")
            and isinstance(tag["__name__"], str)
            and tag["__name__"] in _PATH_KINDS
        ):
            kind = tag["__name__"]
            if location not in replacements:
                missing.append((location, kind))
                return value
            path = replacements[location]
            if not isinstance(path, PurePath) or PathRecord.fields(path)["kind"] != kind:
                raise ValueError(f"Expected a {kind} replacement at {location!r}")
            unused.remove(location)
            return to_serializable_repr(path)

        # Non-string dictionary keys are themselves JSON documents.
        keys = serialized_dictionary_keys(value)
        for key, item in value.items():
            if key == SERIALIZED_DICTIONARY_KEYS_FIELD and keys:
                value[key] = [
                    json.dumps(
                        visit(
                            json.loads(raw, object_pairs_hook=unique_json_fields),
                            (*location, key, i),
                        )
                    )
                    for i, raw in enumerate(keys)
                ]
            else:
                value[key] = visit(item, (*location, key))
        return value

    repaired = visit(json.loads(data, object_pairs_hook=unique_json_fields), ())
    if missing:
        raise ValueError(f"Missing original paths {missing!r}")
    if unused:
        raise ValueError(f"Unused replacements {unused!r}")
    return json.dumps(repaired)
