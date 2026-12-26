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
What from_json is willing to construct, values added in 1.6.0 (enum members
and frozensets), and dictionaries whose keys look like the format's own.
"""

import enum
import json
import pickle
from collections import OrderedDict
from dataclasses import dataclass

import pytest

from serializable import (
    DataclassSerializable,
    Serializable,
    from_json,
    from_serializable_repr,
    to_json,
    to_serializable_repr,
)

from .common import eq_


class Color(enum.Enum):
    RED = 1
    GREEN = "green"
    PAIR = (1, 2)


class Permission(enum.Flag):
    READ = 1
    WRITE = 2


class Level(enum.IntEnum):
    LOW = 1
    HIGH = 2


class Mode(enum.StrEnum):
    FAST = "fast"
    ACCURATE = "accurate"


class IntPerm(enum.IntFlag):
    READ = 1
    WRITE = 2
    EXEC = 4


class CustomDict(dict):
    pass


class ReservedClassKeyObject(Serializable):
    def __init__(self, x):
        self.x = x

    def to_dict(self):
        return {"__class__": self.x}


class NameModuleFieldsObject(Serializable):
    def __init__(self, __name__, __module__):
        self.__name__ = __name__
        self.__module__ = __module__

    def to_dict(self):
        return {"__name__": self.__name__, "__module__": self.__module__}


class Painted(Serializable):
    def __init__(self, color, tags):
        self.color = color
        self.tags = tags


class Outer:
    class Inner:
        pass


calls = []


def record_call(*args, **kwargs):
    calls.append((args, kwargs))


def _repr_of(obj):
    return {"__module__": obj.__module__, "__name__": obj.__qualname__}


@pytest.mark.parametrize(
    "payload",
    [
        {"__class__": _repr_of(record_call), "__value__": "x"},
        {"__class__": _repr_of(record_call)},
        {"__class__": _repr_of(record_call), "x": 1},
    ],
)
def test_function_as_class_is_not_called(payload):
    calls.clear()
    with pytest.raises(ValueError, match="to be a class"):
        from_json(json.dumps(payload))
    with pytest.raises(ValueError, match="to be a class"):
        from_serializable_repr(payload)
    eq_(calls, [])


def test_value_only_constructs_collections_and_enums():
    # for any other class __value__ is a keyword like any other, which these reject
    payload = {"__class__": _repr_of(Painted), "__value__": "x"}
    with pytest.raises(TypeError, match="__value__"):
        from_json(json.dumps(payload))
    payload = {"__class__": {"__module__": "builtins", "__name__": "bytearray"}, "__value__": 10}
    with pytest.raises(TypeError):
        from_serializable_repr(payload)


class Box(Serializable):
    """Uses the format's own key name for its state."""

    def __init__(self, value):
        self.value = value

    def to_dict(self):
        return {"__value__": self.value}

    @classmethod
    def from_dict(cls, state_dict):
        return cls(state_dict["__value__"])


def test_class_with_value_key_in_its_own_state_roundtrips():
    eq_(Box(3), from_json(Box(3).to_json()))
    eq_(Box([Box(1)]), from_serializable_repr(to_serializable_repr(Box([Box(1)]))))


class Opaque:
    """No value-based equality, and nothing serializable about it."""

    def __init__(self):
        self.handle = object()


class Handles(enum.Enum):
    FIRST = Opaque()
    SECOND = Opaque()
    ALSO_FIRST = FIRST


def test_enum_member_is_written_by_name():
    eq_(to_serializable_repr(Color.RED), {"__class__": _repr_of(Color), "__member__": "RED"})
    assert from_json(to_json(Handles.SECOND)) is Handles.SECOND
    assert from_json(to_json(Handles.ALSO_FIRST)) is Handles.FIRST


def test_enum_member_written_by_value_in_1_6_0_still_loads():
    assert from_serializable_repr({"__class__": _repr_of(Color), "__value__": 1}) is Color.RED


def test_unknown_enum_member_name():
    with pytest.raises(ValueError, match="no member named 'PURPLE'"):
        from_serializable_repr({"__class__": _repr_of(Color), "__member__": "PURPLE"})


@pytest.mark.parametrize("member", [Color.RED, Color.GREEN, Color.PAIR])
def test_enum_member_roundtrip(member):
    assert from_json(to_json(member)) is member
    assert from_serializable_repr(to_serializable_repr(member)) is member


def test_enum_flag_roundtrip():
    assert from_json(to_json(Permission.READ)) is Permission.READ
    combined = Permission.READ | Permission.WRITE
    eq_(to_serializable_repr(combined), {"__class__": _repr_of(Permission), "__value__": 3})
    eq_(from_json(to_json(combined)), combined)


def test_int_enum_str_enum_and_int_flag_preserve_class_on_roundtrip():
    # #54: IntEnum, StrEnum, and IntFlag (including combined and empty IntFlag) preserve class
    for member in (Level.LOW, Level.HIGH, Mode.FAST, Mode.ACCURATE, IntPerm.READ):
        encoded = to_serializable_repr(member)
        eq_(encoded, {"__class__": _repr_of(type(member)), "__member__": member.name})
        assert from_json(to_json(member)) is member
        assert from_serializable_repr(encoded) is member

    combined = IntPerm.READ | IntPerm.WRITE
    eq_(to_serializable_repr(combined), {"__class__": _repr_of(IntPerm), "__value__": 3})
    restored_combined = from_json(to_json(combined))
    eq_(restored_combined, combined)
    assert type(restored_combined) is IntPerm
    assert type(from_serializable_repr(to_serializable_repr(combined))) is IntPerm

    empty_flag = IntPerm(0)
    eq_(to_serializable_repr(empty_flag), {"__class__": _repr_of(IntPerm), "__value__": 0})
    restored_empty = from_json(to_json(empty_flag))
    eq_(restored_empty, empty_flag)
    assert type(restored_empty) is IntPerm

    # Enum subclasses used as dict keys (including StrEnum keys!) preserve their enum class
    mapping = {Level.LOW: Mode.FAST, Mode.ACCURATE: combined, combined: Level.HIGH}
    restored_mapping = from_json(to_json(mapping))
    eq_(restored_mapping, mapping)
    assert {type(k) for k in restored_mapping} == {Level, Mode, IntPerm}
    assert {type(v) for v in restored_mapping.values()} == {Mode, IntPerm, Level}

    # Passing a raw Enum into from_serializable_repr is rejected
    with pytest.raises(TypeError):
        from_serializable_repr(Level.LOW)


def test_enum_inside_object_and_as_dict_key():
    obj = Painted(Color.RED, frozenset(["a", "b"]))
    eq_(obj, from_json(obj.to_json()))
    eq_(obj, pickle.loads(pickle.dumps(obj)))
    d = {Color.GREEN: [Color.PAIR]}
    eq_(d, from_json(to_json(d)))


def test_frozenset_roundtrip():
    value = {"a": frozenset([1, 2]), frozenset(["k"]): 3}
    restored = from_json(to_json(value))
    eq_(value, restored)
    assert type(restored["a"]) is frozenset


@pytest.mark.parametrize(
    "value",
    [
        {"__name__": "bob"},
        {"__class__": "bob"},
        {"__class__": None, "__name__": 1},
        {"nested": [{"__name__": "bob", "age": 3}]},
        {"__serialized_keys__element_0": "b"},
        {"__serialized_keys__": []},
        {"__serialized_keys__": [1]},
        {"__serialized_keys__": "abc"},
        {"sample": "S1", "__serialized_keys__": ["123", "456"]},
        {"sample": "S1", "__serialized_keys__": ["not-json"]},
        {"__serialized_keys__": ["123"], "__serialized_keys__element_5": "v0"},
        {"__name__": "path", "__module__": "os", "extra": 1},
        {1: 2, "__serialized_keys__notes": 3},
        # #53: plain dicts colliding with class/function, object, collection, or serialized-key tags
        {"__name__": "int", "__module__": "builtins"},
        {"__name__": "system", "__module__": "os"},
        {"__name__": "missing", "__module__": "nonexistent_module_never_imported"},
        {"__class__": Painted},
        {"__class__": Painted, "x": 1},
        {"__class__": len},
        {"__class__": record_call},
        {"__class__": {"__module__": "builtins", "__name__": "tuple"}, "__value__": [1, 2]},
        {"__class__": {"__module__": "builtins", "__name__": "dict"}, "__value__": [["a", 1]]},
        {"__class__": {"__module__": "os", "__name__": "system"}},
        {"__serialized_keys__": ["1"], "__serialized_keys__element_0": "a"},
        {1: "a", "__serialized_keys__element_0": "b"},
        {1: "a", "__serialized_keys__": []},
        OrderedDict([("__name__", "int"), ("__module__", "builtins")]),
    ],
)
def test_plain_dicts_with_format_like_keys_roundtrip(value):
    restored_json = from_json(to_json(value))
    restored_repr = from_serializable_repr(to_serializable_repr(value))
    eq_(value, restored_json)
    eq_(value, restored_repr)
    assert type(restored_json) is type(value)
    assert type(restored_repr) is type(value)


@dataclass(eq=False)
class IdentityKey(DataclassSerializable):
    label: str


def test_distinct_keys_with_identical_fields_keep_both_values():
    data = {IdentityKey("x"): "first", IdentityKey("x"): "second"}
    restored = from_json(to_json(data))
    assert [(k.label, v) for k, v in restored.items()] == [("x", "first"), ("x", "second")]


def test_decoded_key_collision_is_rejected_instead_of_overwriting():
    encoded = to_serializable_repr({1: "first", 2: "second"})
    encoded["__serialized_keys__"] = ["1", "1"]
    with pytest.raises(ValueError, match="same key"):
        from_serializable_repr(encoded)


def test_custom_dict_subclass_with_reserved_keys_is_rejected():
    with pytest.raises(ValueError, match="reserved format keys"):
        to_json(CustomDict({"__name__": "int", "__module__": "builtins"}))
    with pytest.raises(ValueError, match="reserved format keys"):
        to_json(CustomDict({"__class__": Painted}))


def test_object_to_dict_with_reserved_or_name_module_keys():
    with pytest.raises(ValueError, match="reserved key '__class__'"):
        to_json(ReservedClassKeyObject(1))
    obj = NameModuleFieldsObject("int", "builtins")
    restored = NameModuleFieldsObject.from_json(obj.to_json())
    eq_(restored, obj)


def test_to_serializable_repr_is_injective_on_representation_dicts():
    # Encoding an already serialized representation treats it as plain dict data
    # rather than colliding with live classes/objects.
    value = {(1, 2): Painted(Color.RED, {3}), "cls": Painted}
    first = to_serializable_repr(value)
    second = to_serializable_repr(first)
    assert second != first
    eq_(from_serializable_repr(second), first)
    eq_(from_json(to_json(first)), first)
    eq_(from_serializable_repr(first), value)


def test_malformed_collection_mapping_and_enum_wrappers_are_rejected():
    for payload in (
        {"__class__": _repr_of(tuple), "__value__": "abc"},
        {"__class__": _repr_of(tuple), "__value__": [1], "extra": 2},
        {"__class__": _repr_of(dict), "__value__": "abc"},
        {"__class__": _repr_of(dict), "__value__": [["a", 1, 2]]},
        {"__class__": _repr_of(dict), "__value__": [["a", 1], ["a", 2]]},
        {"__class__": _repr_of(dict), "__value__": [["a", 1]], "extra": 2},
        {"__class__": _repr_of(Color), "__member__": 123},
        {"__class__": _repr_of(Color), "__member__": "RED", "extra": 1},
        {"__class__": _repr_of(Color), "__value__": 1, "extra": 1},
    ):
        with pytest.raises(ValueError):
            from_serializable_repr(payload)
        with pytest.raises(ValueError):
            from_json(json.dumps(payload))


def test_module_path_which_continues_into_a_class():
    # as written by hand or by other tools: the class is part of the "module"
    class_repr = {"__module__": f"{__name__}.Outer", "__name__": "Inner"}
    assert from_serializable_repr(class_repr) is Outer.Inner
    assert from_json(json.dumps(class_repr)) is Outer.Inner


def test_value_does_not_construct_subclasses_of_collections():
    payload = {"__class__": {"__module__": "os", "__name__": "stat_result"}, "__value__": []}
    with pytest.raises(TypeError):
        from_serializable_repr(payload)


def test_name_must_resolve_to_a_class_or_function():
    for name in ("environ", "path"):
        payload = {"__module__": "os", "__name__": name}
        with pytest.raises(ValueError, match="class or function"):
            from_json(json.dumps(payload))


def test_malformed_placeholder_indices_are_left_as_string_keys():
    payload = {
        "__serialized_keys__": ["1", "2"],
        "__serialized_keys__element_0": "a",
        "__serialized_keys__element_-1": "b",
        "__serialized_keys__element_5": "c",
    }
    expected = {1: "a", "__serialized_keys__element_-1": "b", "__serialized_keys__element_5": "c"}
    eq_(from_json(json.dumps(payload)), expected)
    eq_(from_serializable_repr(payload), expected)
