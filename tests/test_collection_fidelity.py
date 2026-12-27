"""Check that JSON retains collection type and cardinality."""

import json
from collections import OrderedDict

import pytest

from serializable import from_json, from_serializable_repr, to_json, to_serializable_repr


@pytest.mark.parametrize("items", [[], [("z", 1), ("a", 2)], [(7, 3), ("a", 4)]])
def test_ordered_mapping_preserves_type_and_operations(items):
    value = [OrderedDict(items)]
    for restored in (
        from_json(to_json(value)),
        from_serializable_repr(to_serializable_repr(value)),
    ):
        (mapping,) = restored
        assert isinstance(mapping, OrderedDict)
        assert list(mapping.items()) == items
        if items:
            assert mapping.popitem(last=False) == items[0]


@pytest.mark.parametrize(
    "payload",
    [
        '{"value": 1, "value": 2}',
        r'{"nested": [{"a": 1, "\u0061": 2}]}',
        json.dumps({"__serialized_keys__": ['{"x":1,"x":2}'], "__serialized_keys__element_0": 1}),
    ],
)
def test_duplicate_json_field_rejected_before_overwrite(payload):
    with pytest.raises(ValueError, match="Duplicate JSON"):
        from_json(payload)


@pytest.mark.parametrize("container", [set, frozenset])
def test_set_must_retain_every_element(container):
    state = to_serializable_repr(container([1, 2]))
    state["__value__"] = [1, True]
    with pytest.raises(ValueError, match="same element"):
        from_serializable_repr(state)
    with pytest.raises(ValueError, match="same element"):
        from_json(json.dumps(state))
    assert from_json(to_json((1, True))) == (1, True)
