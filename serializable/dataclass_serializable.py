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

"""Serialization mixin for classes decorated with ``@dataclass``.

``Serializable`` (the original base class) supplies its own ``__init__``
introspection plus ``__eq__`` / ``__repr__`` / ``__hash__``, which clashes
with the methods ``@dataclass`` generates. ``DataclassSerializable`` is a
lightweight alternative that contributes only the serialization surface —
``to_dict`` / ``from_dict`` / ``to_json`` / ``from_json`` — and leaves
equality, repr, hashing, and ``__init__`` to ``@dataclass``.

Wire format parity with ``Serializable`` is preserved: the underlying
``to_serializable_repr`` helper dispatches on ``obj.to_dict()`` regardless
of which base the class inherits from, so a mixed codebase — some classes
migrated, some still on ``Serializable`` — round-trips JSON cleanly.

Example::

    from dataclasses import dataclass
    from serializable import DataclassSerializable

    @dataclass
    class Point(DataclassSerializable):
        x: float
        y: float

    p = Point(1.0, 2.0)
    assert Point.from_json(p.to_json()) == p
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import fields
from typing import Any, ClassVar, Optional, TypeVar, cast

from .helpers import from_json, to_json
from .keyword_aliases import apply_keyword_aliases

_T = TypeVar("_T", bound="DataclassSerializable")


class DataclassSerializable:
    """Mixin providing ``to_dict`` / ``from_dict`` / ``to_json`` / ``from_json``
    for ``@dataclass``-decorated subclasses, without overriding the dunder
    methods that ``@dataclass`` generates.

    Subclasses may set ``_SERIALIZABLE_KEYWORD_ALIASES`` to migrate old
    field names across releases: map an old name to the new name, or to
    ``None`` to drop it on load. This mirrors the same hook on
    ``Serializable``.
    """

    _SERIALIZABLE_KEYWORD_ALIASES: ClassVar[dict[str, Optional[str]]] = {}

    def to_dict(self) -> dict[str, Any]:
        """Return a dict mapping each dataclass field name to its current
        value. Keys match the ``__init__`` keyword arguments, so
        ``cls(**obj.to_dict())`` reconstructs an equal instance. Fields
        declared with ``init=False`` are left out, since the class computes
        them itself."""
        # subclasses are dataclasses, the mixin itself isn't
        return {f.name: getattr(self, f.name) for f in fields(cast(Any, self)) if f.init}

    @classmethod
    def from_dict(cls: type[_T], state_dict: Mapping[str, Any]) -> _T:
        """Reconstruct an instance from a ``to_dict``-shaped dictionary,
        applying ``_SERIALIZABLE_KEYWORD_ALIASES`` for backwards compat."""
        # An old constructor name may now belong to a computed field.
        kwargs = apply_keyword_aliases(cls, dict(state_dict))
        # versions before 1.5.0 also wrote fields which aren't __init__ arguments
        for f in fields(cast(Any, cls)):
            if not f.init:
                kwargs.pop(f.name, None)
        return cls(**kwargs)

    def to_json(self) -> str:
        """Return a JSON string from which ``from_json`` rebuilds this object."""
        return to_json(self)

    @classmethod
    def from_json(cls: type[_T], json_string: str) -> _T:
        """Reconstruct an instance of this class, or of a subclass, from a
        string produced by ``to_json``. The class built is the one the JSON
        names.

        Raises ``ValueError`` if the JSON holds anything else, such as
        another class or a plain dict. Use the module-level
        ``serializable.from_json`` to load JSON whose type isn't known in
        advance."""
        obj = from_json(json_string)
        if not isinstance(obj, cls):
            raise ValueError(
                f"{cls.__name__}.from_json: the JSON holds {type(obj).__name__}, "
                f"not {cls.__name__}; use serializable.from_json to load any type"
            )
        return obj

    def __reduce__(self) -> tuple[Any, ...]:
        """Pickle via the same to_dict / from_dict path used for JSON so
        pickled objects round-trip even when field order or internal
        representation changes between releases. Pickles written before
        serializable 1.2.0 call from_serializable_repr instead, which remains
        supported."""
        return (type(self).from_dict, (self.to_dict(),))
