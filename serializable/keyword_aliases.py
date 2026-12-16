# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""
Migrate renamed or removed constructor keywords when loading old data.

Both ``Serializable`` and ``DataclassSerializable`` let a class declare
``_SERIALIZABLE_KEYWORD_ALIASES``, a dict mapping an old keyword to its new
name, or to ``None`` if the keyword was removed.
"""

from __future__ import annotations

from typing import Any


def _resolve_keyword_aliases(
    aliases: dict[str, str | None],
) -> dict[str, tuple[str | None, int]]:
    """Resolve chained keyword aliases to ``(final_target, depth)`` with cycle checks."""
    resolved: dict[str, tuple[str | None, int]] = {}
    for start in aliases:
        if start in resolved:
            continue
        path: list[str] = []
        seen: set[str] = set()
        current: str | None = start
        while current and current in aliases:
            if current in resolved:
                final_target, tail_depth = resolved[current]
                for offset, name in enumerate(reversed(path), start=1):
                    resolved[name] = (final_target, tail_depth + offset)
                break
            if current in seen:
                cycle_start = path.index(current)
                cycle = " -> ".join([*path[cycle_start:], current])
                raise ValueError(f"Cyclic keyword alias declaration: {cycle}")
            seen.add(current)
            path.append(current)
            current = aliases[current]
        else:
            final_target = current or None
            for offset, name in enumerate(reversed(path), start=1):
                resolved[name] = (final_target, offset)
    return resolved


def apply_keyword_aliases(cls: type, kwargs: dict[str, Any]) -> dict[str, Any]:
    """
    Rename or drop old keyword arguments using a class's declared aliases.

    Every class in ``cls``'s method resolution order contributes its own
    ``_SERIALIZABLE_KEYWORD_ALIASES`` declaration (more-derived classes win
    when both declare the same old name). Chained renames are followed to their
    final target independently of declaration order, raising ``ValueError`` if
    aliases form a cycle. For each aliased key present in ``kwargs``, the old
    entry is removed and its value is stored under the final name unless the
    alias resolves to ``None`` or empty (the keyword was removed) or a newer
    name in the chain or the final name was already supplied in ``kwargs``.

    Parameters
    ----------
    cls : type
        Class whose aliases apply, typically the class being reconstructed.

    kwargs : dict
        Keyword arguments for ``cls``'s constructor. Modified in place.

    Returns
    -------
    dict
        The same ``kwargs`` object, updated.
    """
    merged_aliases: dict[str, str | None] = {}
    for klass in cls.__mro__:
        own_aliases = vars(klass).get("_SERIALIZABLE_KEYWORD_ALIASES")
        if own_aliases:
            for old_name, new_name in own_aliases.items():
                merged_aliases.setdefault(old_name, new_name)
    if not merged_aliases:
        return kwargs

    resolved = _resolve_keyword_aliases(merged_aliases)
    pending: list[tuple[int, str | None, Any]] = []
    for old_name in list(kwargs):
        if old_name in resolved:
            target, depth = resolved[old_name]
            pending.append((depth, target, kwargs.pop(old_name)))

    pending.sort(key=lambda item: item[0])
    for _, target, value in pending:
        if target and target not in kwargs:
            kwargs[target] = value
    return kwargs
