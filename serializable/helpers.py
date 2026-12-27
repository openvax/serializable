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
Helper functions for deconstructing classes, functions, and user-defined
objects into serializable types.
"""

from __future__ import annotations

import inspect
import json
import pathlib
from collections import OrderedDict
from enum import Enum
from functools import lru_cache
from types import BuiltinFunctionType, FunctionType
from typing import Any, Union

from .primitive_types import PRIMITIVE_TYPES

_EXACT_PRIMITIVE_TYPES = frozenset(PRIMITIVE_TYPES)


def init_arg_names(obj: Any) -> tuple[str, ...]:
    """
    Names of the positional arguments to the __init__ method of this
    object's class (excluding self).

    Keyword-only arguments are deliberately excluded, so a class can accept
    constructor options which aren't part of its serialized state.
    """
    # mypy doesn't consider classes Hashable
    return _class_init_arg_names(type(obj))  # type: ignore[arg-type]


# Cached per class since this is called on every to_dict/__eq__/__hash__ of
# a Serializable which doesn't override to_dict. Assumes a class's __init__
# isn't replaced after its first instance has been serialized.
@lru_cache(maxsize=1024)
def _class_init_arg_names(cls):
    # doing something wildly hacky by pulling out the arguments to
    # __init__ and hoping that they match fields defined on the object
    try:
        # look through decorators which used functools.wraps
        init_code = inspect.unwrap(cls.__init__).__code__
    except AttributeError as exc:
        # if object is a namedtuple then we can return its fields
        # as the required initial args
        if hasattr(cls, "_fields"):
            return cls._fields
        # a class which defines neither __init__ nor __new__ takes no args
        if cls.__init__ is object.__init__ and cls.__new__ is object.__new__:
            return ()
        raise ValueError(f"Cannot determine args to {cls.__qualname__}.__init__") from exc
    # drop self argument
    return init_code.co_varnames[1 : init_code.co_argcount]


def simple_object_to_dict(self: object) -> dict[str, Any]:
    """
    Map each positional __init__ argument name of an object's class to the
    attribute of the same name. This is Serializable's default to_dict.

    Raises AttributeError if the object has no attribute for an argument, and
    ValueError if its class's __init__ arguments can't be determined.
    """
    return {name: getattr(self, name) for name in init_arg_names(self)}


# CPython 3.13 reported pathlib._local for public classes. Store only
# the stable public names and recognize that historical spelling on read.
_PATH_KINDS = {
    cls.__name__: cls
    for cls in (
        pathlib.PosixPath,
        pathlib.WindowsPath,
        pathlib.PurePosixPath,
        pathlib.PureWindowsPath,
    )
}
_PATH_CLASSES = (*_PATH_KINDS.values(), pathlib.Path, pathlib.PurePath)


class PathRecord:
    """Wire type for pathlib values.

    Older readers call the recorded class with keyword arguments. On Python
    3.12 and 3.13 pathlib ignores those arguments and returns ".". A dedicated
    type makes older readers reject the record instead.
    """

    @staticmethod
    def fields(path: pathlib.PurePath) -> dict[str, str]:
        """Keep the path flavor and spelling without consulting the filesystem."""
        if type(path) not in _PATH_CLASSES:
            raise ValueError(f"Path subclass {type(path).__qualname__} needs its own serializer")
        return {"kind": type(path).__name__, "text": str(path)}

    @staticmethod
    def from_dict(state: dict[str, Any]) -> pathlib.PurePath:
        """Restore only supported standard-library types, without changing flavor."""
        kind = state.get("kind")
        text = state.get("text")
        if (
            state.keys() != {"kind", "text"}
            or type(kind) is not str
            or kind not in _PATH_KINDS
            or type(text) is not str
            or not text
        ):
            raise ValueError("Invalid serialized path record")
        try:
            return _PATH_KINDS[kind](text)
        except NotImplementedError as exc:
            raise ValueError(f"Cannot restore a concrete {kind} on this platform") from exc


_MODULE_LOOKUP_CACHE: dict = {}


def _lookup_value(module_string, name):
    if module_string == "pathlib._local" and (name in _PATH_KINDS or name in ("Path", "PurePath")):
        module_string = "pathlib"
    key = (module_string, name)
    if key in _MODULE_LOOKUP_CACHE:
        return _MODULE_LOOKUP_CACHE[key]

    module_parts = module_string.split(".")
    value = None
    n_imported = 0
    for i in range(1, len(module_parts) + 1):
        try:
            # try importing successively longer chains of
            # sub-modules but break when we hit something that's
            # not a module but actually data
            qualified_name = ".".join(module_parts[:i])
            value = __import__(qualified_name, fromlist=module_parts[: i - 1])
        except ImportError:
            break
        n_imported = i

    if value is None:
        raise ImportError(module_parts[0])
    # once we've imported as much as we can, continue with getattr
    # lookups
    for attribute_name in module_parts[n_imported:] + name.split("."):
        value = getattr(value, attribute_name)
    _MODULE_LOOKUP_CACHE[key] = value
    return value


def _importable_representation(obj):
    """
    Module and qualified name from which a class or function can be looked up
    again. Raises ValueError for objects which can't be reached that way.
    """
    module_name = obj.__module__
    qualified_name = obj.__qualname__
    if module_name is None or "<" in qualified_name:
        # e.g. "f.<locals>.C", "<lambda>" or a builtin method such as [].append
        raise ValueError(
            f"Can't serialize {obj}: only classes and functions which can be looked up by "
            f"name in a module are supported (got {module_name}.{qualified_name})"
        )
    return {"__module__": module_name, "__name__": qualified_name}


def class_to_serializable_representation(cls):
    """
    Given a class, return two strings:
        - fully qualified import path for its module
        - qualified name of the class (e.g. "Outer.Inner" for a nested class)

    The class can be reconstructed from these two strings by calling
    from_serializable_repr on the returned dictionary.

    Raises ValueError for a class defined inside a function, which can't be
    looked up by name.
    """
    if cls in _PATH_CLASSES:
        return {"__module__": "pathlib", "__name__": cls.__name__}
    return _importable_representation(cls)


def function_to_serializable_representation(fn):
    """
    Converts a Python function into a serializable representation. Does not
    currently work for methods, lambdas, functions defined inside another
    function or functions with closure data.
    """
    if type(fn) not in (FunctionType, BuiltinFunctionType):
        raise ValueError(f"Can't serialize {fn} : {type(fn)}, must be globally defined function")

    if hasattr(fn, "__closure__") and fn.__closure__ is not None:
        raise ValueError(f"No serializable representation for closure {fn}")

    return _importable_representation(fn)


# the only kinds of object which are written as a module and a name
_LOOKED_UP_BY_NAME = (type, FunctionType, BuiltinFunctionType)

# the builtin classes whose instances are written as
# {"__class__": ..., "__value__": [...]}
_COLLECTIONS_BUILT_FROM_VALUE = (set, frozenset, tuple)

# the mapping classes whose metadata-colliding instances are written as
# {"__class__": ..., "__value__": [[key, value], ...]}
_MAPPINGS_BUILT_FROM_ITEMS = (dict, OrderedDict)

SERIALIZED_DICTIONARY_KEYS_FIELD = "__serialized_keys__"
SERIALIZED_DICTIONARY_KEYS_ELEMENT_PREFIX = SERIALIZED_DICTIONARY_KEYS_FIELD + "element_"


def index_to_serialized_key_name(index):
    """
    Placeholder key, such as __serialized_keys__element_3, that stands for the
    non-string dictionary key at this index of the serialized key list.
    Inverse of parse_serialized_keys_index.
    """
    return f"{SERIALIZED_DICTIONARY_KEYS_ELEMENT_PREFIX}{index:d}"


def parse_serialized_keys_index(name):
    """
    Given a field name such as __serialized_keys__element_10 returns the integer 10
    but returns None for other strings.
    """
    if name.startswith(SERIALIZED_DICTIONARY_KEYS_ELEMENT_PREFIX):
        index = name[len(SERIALIZED_DICTIONARY_KEYS_ELEMENT_PREFIX) :]
        if index.isascii() and index.isdigit():
            return int(index)
    return None


def _dict_collides_with_format_keys(x) -> bool:
    """Return True if writing ``x`` as a flat JSON object would collide with wire metadata."""
    if "__class__" in x:
        return True
    if len(x) == 2 and "__name__" in x and "__module__" in x:
        return True
    if SERIALIZED_DICTIONARY_KEYS_FIELD in x:
        return True
    has_non_str_key = False
    has_placeholder_key = False
    for k in x:
        if type(k) is not str:
            has_non_str_key = True
        elif parse_serialized_keys_index(k) is not None:
            has_placeholder_key = True
        if has_non_str_key and has_placeholder_key:
            return True
    return False


def dict_to_serializable_repr(x):
    """
    Recursively convert a mapping into a serializable representation.

    OrderedDict instances and plain dictionaries that collide with format metadata
    (``"__class__"``, ``{"__name__", "__module__"}``, ``"__serialized_keys__"``,
    or non-string keys mixed with ``"__serialized_keys__element_*"``) are
    wrapped as ``{"__class__": ..., "__value__": [[k, v], ...]}`` so arbitrary
    user dictionaries round-trip without triggering imports or type confusion.
    Other dictionaries with non-string keys (including ``StrEnum`` keys) encode
    those keys in ``__serialized_keys__`` with one placeholder index per key.
    """
    if type(x) is OrderedDict or _dict_collides_with_format_keys(x):
        if type(x) not in _MAPPINGS_BUILT_FROM_ITEMS:
            raise ValueError(
                f"Can't serialize {type(x).__qualname__} containing reserved format keys"
            )
        return {
            "__class__": class_to_serializable_representation(type(x)),
            "__value__": [[to_serializable_repr(k), to_serializable_repr(v)] for k, v in x.items()],
        }
    # list of JSON representations of hashable objects which were
    # used as keys in this dictionary
    serialized_key_list = []
    # use the class of x rather than plain dict since we might want to convert
    # derived classes such as OrderedDict
    result = type(x)()
    for k, v in x.items():
        if type(k) is not str:
            # JSON does not support non-string keys (or StrEnum keys whose
            # enum class must be preserved), so store each key's JSON encoding
            # in a side list and reference it by index.
            serialized_key_list.append(to_json(k))
            k = index_to_serialized_key_name(len(serialized_key_list) - 1)
        result[k] = to_serializable_repr(v)
    if serialized_key_list:
        result[SERIALIZED_DICTIONARY_KEYS_FIELD] = serialized_key_list
    return result


def _object_state_to_serializable_repr(
    raw_state: dict[Any, Any], owner_cls: type
) -> dict[Any, Any]:
    """Encode a user-defined object's ``to_dict()`` mapping without wrapping it as a plain dict."""
    if "__class__" in raw_state:
        raise ValueError(
            f"Can't serialize {owner_cls.__qualname__}: to_dict() contains reserved key '__class__'"
        )
    if SERIALIZED_DICTIONARY_KEYS_FIELD in raw_state:
        raise ValueError(
            f"Can't serialize {owner_cls.__qualname__}: to_dict() contains reserved key "
            f"{SERIALIZED_DICTIONARY_KEYS_FIELD!r}"
        )
    has_non_str_key = any(type(k) is not str for k in raw_state)
    serialized_key_list = []
    result: dict[Any, Any] = {}
    for k, v in raw_state.items():
        if type(k) is not str:
            serialized_key_list.append(to_json(k))
            k = index_to_serialized_key_name(len(serialized_key_list) - 1)
        elif has_non_str_key and parse_serialized_keys_index(k) is not None:
            raise ValueError(
                f"Can't serialize {owner_cls.__qualname__}: to_dict() mixes non-string keys "
                f"with reserved key {k!r}"
            )
        result[k] = to_serializable_repr(v)
    if serialized_key_list:
        result[SERIALIZED_DICTIONARY_KEYS_FIELD] = serialized_key_list
    return result


def serialized_dictionary_keys(x: dict[str, Any]) -> list[str]:
    """Identify the key table only if accompanied by a matching placeholder."""
    serialized_keys = x.get(SERIALIZED_DICTIONARY_KEYS_FIELD)
    if (
        isinstance(serialized_keys, list)
        and serialized_keys
        and all(isinstance(serialized_key, str) for serialized_key in serialized_keys)
        and any(
            (idx := parse_serialized_keys_index(k)) is not None and idx < len(serialized_keys)
            for k in x
        )
    ):
        return serialized_keys
    return []


def _from_reconstructed_dict(x):
    """
    Given a dictionary from a serializable representation whose values have
    already been reconstructed, return the object it represents: a class or
    function, an instance of a user-defined class, or a dictionary (restoring
    any non-string keys). May modify `x`.

    This is the most hackish part since we rely on key names such as
    __name__, __class__, __module__ as metadata about how to reconstruct
    an object.

    TODO:
        It would be cleaner to always wrap each object in a layer of type
        metadata and then have an inner dictionary which represents the
        flattened result of to_dict() for user-defined objects.
    """
    name, module_name = x.get("__name__"), x.get("__module__")
    if len(x) == 2 and isinstance(name, str) and isinstance(module_name, str):
        value = _lookup_value(module_name, name)
        if not isinstance(value, _LOOKED_UP_BY_NAME):
            raise ValueError(
                f"Expected {module_name}.{name} to be a class or function but got {type(value)}"
            )
        return value

    serialized_keys = serialized_dictionary_keys(x)
    if serialized_keys:
        non_string_key_objects = [from_json(serialized_key) for serialized_key in serialized_keys]
        converted_dict = type(x)()
        for k, v in x.items():
            if k == SERIALIZED_DICTIONARY_KEYS_FIELD:
                continue
            serialized_key_index = parse_serialized_keys_index(k)
            if serialized_key_index is not None and serialized_key_index < len(
                non_string_key_objects
            ):
                k = non_string_key_objects[serialized_key_index]
            if k in converted_dict:
                raise ValueError("Distinct serialized dictionary keys decoded to the same key")
            converted_dict[k] = v
        x = converted_dict

    class_object = x.get("__class__")
    if not isinstance(class_object, type):
        if callable(class_object):
            # only classes are ever written here, so a function is either a
            # mistake or an attempt to have us call it
            raise ValueError(f"Expected __class__ to be a class but got {class_object}")
        # a dictionary which isn't an object, even if it has a "__class__" key
        return x
    del x["__class__"]
    if class_object in _PATH_CLASSES:
        raise ValueError(
            f"Legacy {class_object.__name__} record lacks the original path. "
            "Use repair_json_paths with a verified replacement or recreate the archive."
        )
    if issubclass(class_object, Enum):
        if "__member__" in x and len(x) == 1:
            member_name = x["__member__"]
            if not isinstance(member_name, str):
                raise ValueError(
                    f"Expected enum member name for {class_object.__qualname__} to be str, "
                    f"got {type(member_name).__qualname__}"
                )
            try:
                return class_object[member_name]
            except KeyError:
                raise ValueError(
                    f"{class_object.__qualname__} has no member named {member_name!r}"
                ) from None
        if "__value__" in x and len(x) == 1:
            return class_object(x["__value__"])
        if "__member__" in x or "__value__" in x:
            raise ValueError(
                f"Malformed serialized enum representation for {class_object.__qualname__}"
            )
    elif class_object in _COLLECTIONS_BUILT_FROM_VALUE:
        if len(x) == 1 and "__value__" in x:
            raw_items = x["__value__"]
            if not isinstance(raw_items, list):
                raise ValueError(
                    f"Expected {class_object.__qualname__} __value__ to be a list, "
                    f"got {type(raw_items).__qualname__}"
                )
            restored_items = class_object(raw_items)
            if len(restored_items) != len(raw_items):
                raise ValueError("Distinct serialized set entries decoded to the same element")
            return restored_items
        raise ValueError(f"Malformed serialized {class_object.__qualname__} representation")
    elif class_object in _MAPPINGS_BUILT_FROM_ITEMS:
        if len(x) == 1 and "__value__" in x:
            raw_items = x["__value__"]
            if not isinstance(raw_items, list):
                raise ValueError(
                    f"Expected {class_object.__qualname__} __value__ to be a list of "
                    f"[key, value] pairs, got {type(raw_items).__qualname__}"
                )
            restored = class_object()
            for entry in raw_items:
                if not isinstance(entry, list) or len(entry) != 2:
                    raise ValueError(
                        f"Expected {class_object.__qualname__} item to be a [key, value] pair"
                    )
                k, v = entry
                if k in restored:
                    raise ValueError("Distinct serialized dictionary keys decoded to the same key")
                restored[k] = v
            return restored
        raise ValueError(f"Malformed serialized {class_object.__qualname__} representation")
    # for any other class "__value__" is a field like any other, never a
    # single positional argument
    if hasattr(class_object, "from_dict"):
        return class_object.from_dict(x)
    return class_object(**x)


def from_serializable_dict(x):
    """
    Reconstruct a dictionary, or the object it represents, by recursively
    reconstructing all its keys and values. Does not modify `x`.
    """
    converted_dict = type(x)()
    for k, v in x.items():
        converted_dict[k] = from_serializable_repr(v)
    return _from_reconstructed_dict(converted_dict)


def list_to_serializable_repr(x):
    """
    Convert each element of a list (or other iterable) with to_serializable_repr,
    returning a new list.
    """
    return [to_serializable_repr(element) for element in x]


def to_dict(obj: Any) -> dict[str, Any]:
    """
    If value isn't a primitive scalar or collection then it needs to
    either implement to_dict (instances of Serializable) or have member
    data matching each required arg of __init__.
    """
    if isinstance(obj, dict):
        return obj
    if hasattr(obj, "to_dict"):
        return obj.to_dict()
    if isinstance(obj, pathlib.PurePath):
        return PathRecord.fields(obj)
    try:
        return simple_object_to_dict(obj)
    except Exception as exc:
        raise ValueError(f"Cannot convert {obj} : {type(obj)} to dictionary") from exc


def to_serializable_repr(x: Any) -> Any:
    """
    Convert an instance of Serializable or a primitive collection containing
    such instances into serializable types.
    """
    t = type(x)
    if t in _EXACT_PRIMITIVE_TYPES:
        return x
    if isinstance(x, pathlib.PurePath) and not hasattr(x, "to_dict"):
        return {
            "__class__": class_to_serializable_representation(PathRecord),
            **PathRecord.fields(x),
        }
    if isinstance(x, Enum) and not hasattr(x, "to_dict"):
        # preserve Enum class for Enum, IntEnum, StrEnum, Flag, and IntFlag
        class_repr = class_to_serializable_representation(t)
        if x.name is not None and t.__members__.get(x.name) is x:
            # by name, so the member's value doesn't have to be serializable
            return {"__class__": class_repr, "__member__": x.name}
        # a combination of flags (or empty flag) has no single member name
        return {"__class__": class_repr, "__value__": to_serializable_repr(x.value)}
    if isinstance(x, PRIMITIVE_TYPES) and not hasattr(x, "to_dict"):
        return x
    if isinstance(x, list) and not hasattr(x, "to_dict"):
        return list_to_serializable_repr(x)
    if t in _COLLECTIONS_BUILT_FROM_VALUE:
        return {
            "__class__": class_to_serializable_representation(t),
            "__value__": list_to_serializable_repr(x),
        }
    if isinstance(x, dict) and not hasattr(x, "to_dict"):
        return dict_to_serializable_repr(x)
    if isinstance(x, (FunctionType, BuiltinFunctionType)):
        return function_to_serializable_representation(x)
    if isinstance(x, type):
        return class_to_serializable_representation(x)
    raw_state = to_dict(x)
    if not isinstance(raw_state, dict):
        raise ValueError(
            f"Expected to_dict() of {t.__qualname__} to return a dict, "
            f"got {type(raw_state).__qualname__}"
        )
    state_dictionary = _object_state_to_serializable_repr(raw_state, t)
    state_dictionary["__class__"] = class_to_serializable_representation(t)
    return state_dictionary


def from_serializable_repr(x: Any) -> Any:
    """
    Inverse of to_serializable_repr. Does not modify `x`.
    """
    t = type(x)
    if t in _EXACT_PRIMITIVE_TYPES:
        return x
    if isinstance(x, Enum):
        raise TypeError(f"Cannot convert {x} : {t} from serializable representation to object")
    if isinstance(x, PRIMITIVE_TYPES):
        return x
    if isinstance(x, list):
        return t([from_serializable_repr(element) for element in x])
    if isinstance(x, dict):
        return from_serializable_dict(x)
    raise TypeError(f"Cannot convert {x} : {t} from serializable representation to object")


def to_json(x: Any) -> str:
    """
    Returns JSON representation of a given Serializable instance or
    other primitive object.

    Raises ValueError for NaN or infinite floats, which have no standard
    JSON representation.
    """
    return json.dumps(to_serializable_repr(x), allow_nan=False)


def unique_json_fields(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """Reject duplicate fields before the JSON parser can discard values."""
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("Duplicate JSON object field")
    return data


def from_json(json_string: Union[str, bytes]) -> Any:
    """
    Inverse of to_json. Objects are reconstructed bottom-up while parsing,
    rejecting duplicate object fields before reconstructing their owner.

    Accepts the NaN and Infinity literals which older versions of
    serializable wrote.
    """
    return json.loads(
        json_string,
        object_pairs_hook=lambda pairs: _from_reconstructed_dict(unique_json_fields(pairs)),
    )
