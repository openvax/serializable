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


from __future__ import annotations

import os
import stat
from collections.abc import Mapping
from pathlib import Path
from typing import Any, ClassVar, Optional, TypeVar, Union
from uuid import uuid4

from .helpers import from_json, simple_object_to_dict, to_json
from .keyword_aliases import apply_keyword_aliases

_T = TypeVar("_T", bound="Serializable")


class Serializable:
    """
    Base class for user-defined objects which provides default
    methods such as to_json, from_json, __reduce__, and from_dict

    Relies on the keys of to_dict() matching the arguments to __init__.
    """

    def __str__(self) -> str:
        fields = ", ".join(f"{k}={v}" for (k, v) in self.to_dict().items())
        return f"{self.__class__.__name__}({fields})"

    def __repr__(self) -> str:
        return str(self)

    def __eq__(self, other) -> bool:
        return self.__class__ is other.__class__ and self.to_dict() == other.to_dict()

    def to_dict(self) -> dict[str, Any]:
        """
        Returns a dictionary which can be used to reconstruct an instance
        of a derived class (typically by matching args to __init__). The values
        of the returned dictionary must be primitive atomic types
        (bool, string, int, float), primitive collections
        (int, list, tuple, set) or instances of Serializable.

        The default implementation is to assume all the positional arguments
        to __init__ have fields of the same name on a serializable object.
        Keyword-only arguments are excluded, so they can be used for
        constructor options which aren't part of the serialized state.
        """
        return simple_object_to_dict(self)

    def __hash__(self) -> int:
        return hash(tuple(sorted(self.to_dict().items())))

    # dictionary mapping old keywords to either new names or
    # None if the keyword has been removed from a class
    _SERIALIZABLE_KEYWORD_ALIASES: ClassVar[dict[str, Optional[str]]] = {}

    @classmethod
    def _update_kwargs(cls, kwargs: dict[str, Any]) -> dict[str, Any]:
        """
        Rename any old keyword arguments to preserve backwards compatibility.

        Kept as an overridable hook for from_dict; see apply_keyword_aliases.
        """
        return apply_keyword_aliases(cls, kwargs)

    @classmethod
    def from_dict(cls: type[_T], state_dict: Mapping[str, Any]) -> _T:
        """
        Given a dictionary of flattened fields (result of calling to_dict()),
        returns an instance. Does not modify `state_dict`.
        """
        return cls(**cls._update_kwargs(dict(state_dict)))

    def to_json(self) -> str:
        """
        Returns a string containing a JSON representation of this object.
        """
        return to_json(self)

    @classmethod
    def from_json(cls: type[_T], json_string: str) -> _T:
        """
        Reconstruct an instance of this class, or of a subclass, from a JSON
        string written by to_json. The class built is the one the JSON names.

        Raises ValueError if the JSON holds anything else, such as another
        class or a plain dict. Use the module-level serializable.from_json to
        load JSON whose type isn't known in advance.
        """
        obj = from_json(json_string)
        if not isinstance(obj, cls):
            raise ValueError(
                f"{cls.__name__}.from_json: the JSON holds {type(obj).__name__}, "
                f"not {cls.__name__}; use serializable.from_json to load any type"
            )
        return obj

    def write_json_file(self, path: Union[str, os.PathLike[str]]) -> None:
        """
        Publish a complete UTF-8 JSON file after writing and syncing it.

        Follows symlinks and preserves ordinary permission bits on replacement.
        Publication requires a writable parent directory. Other hard links
        continue to name the previous file.
        """
        data = self.to_json().encode("utf-8")
        destination = Path(path).resolve()
        try:
            mode = destination.stat().st_mode
        except FileNotFoundError:
            mode = None
        else:
            if stat.S_ISDIR(mode):
                raise IsADirectoryError(str(destination))
            if not stat.S_ISREG(mode):
                raise ValueError(f"Expected a regular file at {destination}")
            if (mode & 0o222) == 0 or not os.access(destination, os.W_OK):
                raise PermissionError(str(destination))

        # Use the same directory for an atomic rename. Respect the umask for
        # new files and keep replacements private until permissions are set.
        staged = destination.with_name(f".serializable-{uuid4().hex}.tmp")
        flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY
        fd = os.open(staged, flags, 0o666 if mode is None else 0o600)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            if mode is not None:
                staged.chmod(mode & 0o777)
            os.replace(staged, destination)
        except BaseException:
            staged.unlink(missing_ok=True)
            raise

    @classmethod
    def read_json_file(cls: type[_T], path: Union[str, os.PathLike[str]]) -> _T:
        """
        Construct an instance of this class from the JSON file at `path`.

        Raises ValueError, as from_json does, if the file holds another type.
        """
        with open(path, encoding="utf-8") as f:
            json_string = f.read()
        return cls.from_json(json_string)

    def __reduce__(self) -> tuple[Any, ...]:
        """
        Overriding this method directs the default pickler to reconstruct
        this object using our from_dict method, so pickles survive the same
        changes to a class (e.g. renamed keywords) as JSON does. Values in
        to_dict() are pickled natively.

        Pickles written before serializable 1.2.0 call from_serializable_repr
        instead, which remains supported.
        """
        return (type(self).from_dict, (self.to_dict(),))
