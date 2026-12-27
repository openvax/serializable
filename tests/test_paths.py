"""Lossless pathlib values and explicit recovery for archives with missing path text."""

import json
from dataclasses import dataclass
from pathlib import Path, PurePath, PurePosixPath, PureWindowsPath

import pytest

from serializable import (
    DataclassSerializable,
    from_json,
    from_serializable_repr,
    repair_json_paths,
    to_dict,
    to_json,
    to_serializable_repr,
)


@dataclass
class Locations(DataclassSerializable):
    files: dict[PurePath, list[PurePath]]


@pytest.mark.parametrize(
    "path",
    [
        Path("."),
        Path("relative/../cache"),
        Path("/δ/sequence name"),
        PurePosixPath("//host/a/b"),
        PureWindowsPath(r"C:\data\text file"),
        PureWindowsPath(r"\\server\share\data"),
    ],
)
def test_path_value_type_and_text_survive_nested_round_trip(path, tmp_path, monkeypatch):
    record = Locations({path: [path]})
    state = to_serializable_repr(record)
    payload = record.to_json()
    monkeypatch.chdir(tmp_path)
    for restored in (from_serializable_repr(state), Locations.from_json(payload)):
        (key,) = restored.files
        (value,) = restored.files[key]
        for actual in (key, value):
            assert type(actual) is type(path)
            assert str(actual) == str(path)
    assert from_json(to_json(type(path))) is type(path)


def legacy(name="PosixPath", module="pathlib"):
    return {"__class__": {"__module__": module, "__name__": name}}


@pytest.mark.parametrize("module", ["pathlib", "pathlib._local"])
@pytest.mark.parametrize("name", ["PosixPath", "WindowsPath", "PurePosixPath", "PureWindowsPath"])
def test_legacy_missing_path_is_never_interpreted_as_current_directory(module, name):
    state = {"cache": [legacy(name, module)]}
    with pytest.raises(ValueError, match="original path"):
        from_serializable_repr(state)
    with pytest.raises(ValueError, match="original path"):
        from_json(json.dumps(state))


def test_unsupported_path_subclass_is_not_silently_flattened():
    class AnnotatedPath(PurePosixPath):
        pass

    with pytest.raises(ValueError, match="AnnotatedPath"):
        to_json(AnnotatedPath("/example"))


@pytest.mark.parametrize(
    "changes",
    [
        {"text": ""},
        {"text": None},
        {"text": ["data"]},
        {"kind": "Custom"},
        {"extra": 3},
        {"kind": ["Path"]},
    ],
)
def test_malformed_path_records_are_rejected(changes):
    state = to_serializable_repr(Path("/example"))
    with pytest.raises(ValueError, match="path"):
        from_serializable_repr(state | changes)


def test_path_record_uses_a_tag_old_readers_cannot_misread():
    state = to_serializable_repr(Path("/cache"))
    assert state["__class__"]["__module__"].startswith("serializable.")
    assert state["text"] == to_dict(Path("/cache"))["text"] == str(Path("/cache"))
    assert from_json(to_json(state)) == state


def test_repair_known_paths_in_values_and_encoded_dictionary_keys():
    lost = legacy("PurePosixPath", "pathlib._local")
    old = json.dumps(
        {
            "entries": [lost, legacy("PureWindowsPath")],
            "mapping": {
                "__serialized_keys__element_0": 7,
                "__serialized_keys__": [json.dumps(lost)],
            },
            "literal": {"__serialized_keys__": ["keep this text"]},
        }
    ).encode()
    with pytest.raises(ValueError, match="Missing original paths") as error:
        repair_json_paths(old, {})
    assert "('entries', 1)" in str(error.value)
    assert "('mapping', '__serialized_keys__', 0)" in str(error.value)
    entries = [PurePosixPath("/data"), PureWindowsPath("C:/data")]
    key = PurePosixPath("cache")
    fixed = repair_json_paths(
        old,
        {
            ("entries", 0): entries[0],
            ("entries", 1): entries[1],
            ("mapping", "__serialized_keys__", 0): key,
        },
    )
    assert from_json(fixed) == {
        "entries": entries,
        "mapping": {key: 7},
        "literal": {"__serialized_keys__": ["keep this text"]},
    }
    with pytest.raises(ValueError, match="original path"):
        from_json(old)


def test_recovery_refuses_kind_mismatch_and_never_replaces_intact_records():
    old = json.dumps(legacy("PurePosixPath"))
    with pytest.raises(ValueError, match="PurePosixPath"):
        repair_json_paths(old, {(): PureWindowsPath("C:/wrong")})
    verified = PurePosixPath("/verified")
    fixed = repair_json_paths(old, {(): verified})
    assert from_json(fixed) == verified
    with pytest.raises(ValueError, match="Unused"):
        repair_json_paths(fixed, {(): PurePosixPath("/other")})


def test_recovery_does_not_resolve_user_classes():
    old = json.dumps(
        {
            "__class__": {"__module__": "absent_application_module", "__name__": "A"},
            "source": legacy("PurePosixPath"),
        }
    )
    fixed = repair_json_paths(old, {("source",): PurePosixPath("/source")})
    assert json.loads(fixed)["source"]["text"] == "/source"


def test_foreign_concrete_path_is_not_silently_reinterpreted():
    kind = "WindowsPath" if type(Path()).__name__ == "PosixPath" else "PosixPath"
    record = to_serializable_repr(Path("local"))
    with pytest.raises(ValueError, match=kind):
        from_serializable_repr(record | {"kind": kind})


def test_python_313_path_class_metadata_works_on_other_runtimes():
    assert from_serializable_repr({"__module__": "pathlib._local", "__name__": "Path"}) is Path
