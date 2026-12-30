[![Tests](https://github.com/openvax/serializable/actions/workflows/tests.yml/badge.svg?branch=master)](https://github.com/openvax/serializable/actions/workflows/tests.yml)
[![Coverage Status](https://coveralls.io/repos/github/openvax/serializable/badge.svg?branch=master&service=github)](https://coveralls.io/github/openvax/serializable?branch=master)
[![Documentation](https://github.com/openvax/serializable/actions/workflows/documentation.yml/badge.svg?branch=master)](https://openvax.github.io/serializable/)
[![PyPI](https://img.shields.io/pypi/v/serializable.svg)](https://pypi.org/project/serializable/)
[![PyPI downloads](https://img.shields.io/pypi/dm/serializable.svg)](https://pypistats.org/packages/serializable)

# serializable

serializable saves Python objects as JSON or pickles and reconstructs the same
classes, including nested objects. Subclass `DataclassSerializable` for a
dataclass, or `Serializable` for a class whose constructor arguments describe
its state. It is the serialization layer of the OpenVax libraries:
[varcode](https://github.com/openvax/varcode) and
[vaxrank](https://github.com/openvax/vaxrank) results,
[pyensembl](https://github.com/openvax/pyensembl) genomes and
[sercol](https://github.com/openvax/sercol) collections all save and reload
through it.

## Install

```sh
python -m pip install serializable
```

Python 3.11 or later is required.

## Quick start

```python
from dataclasses import dataclass
from serializable import DataclassSerializable

@dataclass
class Point(DataclassSerializable):
    x: float
    y: float

point = Point(1.0, 2.0)
restored = Point.from_json(point.to_json())
print(point.to_dict())
print(restored)
print(restored == point)
```

```text
{'x': 1.0, 'y': 2.0}
Point(x=1.0, y=2.0)
True
```

`to_dict()` gives the constructor fields; `to_json()` also records the class
and its module so `from_json()` can rebuild it. The dataclass keeps its own
generated constructor, equality, representation and hashing. The recorded module and
class must be importable when loading, so load data only from sources you
trust. A class or function defined inside another function can't be looked
up again, so serializing it raises `ValueError`.

## Paths and older archives

Version 2.1 preserves standard `pathlib` values and rejects older path records
that have no filename. Upgrade readers before saving new path records.
See [Recover missing paths](https://openvax.github.io/serializable/guides/migration/#recover-missing-paths)
to repair a copy from verified values using `repair_json_paths`.

## Documentation

The [documentation](https://openvax.github.io/serializable/) covers, in
reading order:

1. [Getting started](https://openvax.github.io/serializable/): the example
   above, choosing a base class, and the format's limits.
2. [Save classes and files](https://openvax.github.io/serializable/guides/objects/):
   constructor-based classes, JSON files, pickles and nested containers.
3. [Change field names](https://openvax.github.io/serializable/guides/migration/):
   read data written before a constructor argument was renamed.
4. [API reference](https://openvax.github.io/serializable/reference/).

## Development

```sh
./develop.sh   # strict editable install with dev dependencies into .venv
./format.sh   # ruff format
./lint.sh     # ruff check, ruff format --check and ty
./test.sh     # pytest with coverage
python -m pip install -r requirements-docs.txt
./docs.sh     # mkdocs build --strict, then a rendered-link check
python scripts/check_docs_examples.py   # run docs examples, compare output
```

To install a checkout into another environment, use a strict editable install
so type checkers in projects which depend on serializable can find it:

```sh
python -m pip install -C editable_mode=strict -e .
```

Rerun that after adding or renaming a file in `serializable/`, or after
deleting the checkout's `build/` directory, which is where the installed link
tree lives. Edits to existing files are picked up immediately.

Every PR bumps `serializable/version.py`. Maintainers release with
`./deploy.sh` from a clean `master`. Use `./deploy.sh --dry-run` to stop before
upload. Both paths and CI run `./scripts/check_wheel.sh path/to/package.whl`.
It installs the wheel in a fresh environment, runs `pip check`, verifies the
import and version, and round-trips JSON outside the source tree.

## License

Apache 2.0; see [LICENSE](https://github.com/openvax/serializable/blob/master/LICENSE).
