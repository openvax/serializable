# Change field names

Use `_SERIALIZABLE_KEYWORD_ALIASES` when constructor fields change. Both base
classes support this mapping: an old name maps to its replacement, or to
`None` when the field should be discarded. A value already provided under the
new name takes precedence.

```python
from dataclasses import dataclass
from typing import ClassVar
from serializable import DataclassSerializable

@dataclass
class Sample(DataclassSerializable):
    name: str
    _SERIALIZABLE_KEYWORD_ALIASES: ClassVar[dict] = {
        "label": "name",
        "obsolete": None,
    }

print(Sample.from_dict({"label": "tumor", "obsolete": 7}))
print(Sample.from_dict({"label": "old", "name": "new"}))
```

```text
Sample(name='tumor')
Sample(name='new')
```

The mapping changes constructor keywords; it does not migrate module names or
class names recorded in JSON. Keep the recorded class importable, or provide
an explicit application-level migration for stored representations.

Both base classes apply the mapping with
`serializable.keyword_aliases.apply_keyword_aliases(cls, kwargs)`. Call it
yourself in a custom `from_dict` to keep the same migration rules.

## Recover missing paths

Some older archives recorded only the path class. No filename remains in
those records. Version 2.1 stops instead of silently using the working
directory. Keep the original file. Obtain each missing value from a trusted
source, such as the configuration used to generate the archive.

Pass an empty mapping to `repair_json_paths` to list missing locations and
types in a `ValueError`. Specify every location as a tuple of field names and
array offsets, starting from the encoded JSON root. The root itself is
`()`. Supply paths of the indicated types.

```python
from pathlib import PurePosixPath
from serializable import from_json, repair_json_paths

old = '{"cache": {"__class__": {"__module__": "pathlib", "__name__": "PurePosixPath"}}}'
fixed = repair_json_paths(old, {("cache",): PurePosixPath("/verified/cache")})
print(from_json(fixed)["cache"])
```

```text
/verified/cache
```

For example, a non-string key may appear at
`("samples", "__serialized_keys__", 0)`. Missing, extra and wrong-type
replacements raise an error. Repair works on JSON without importing the
application classes. Verify the result before saving it to a new file.
Only pass trusted data to `from_json`. If an earlier reader already wrote
the incorrect value as a literal `"."`, it cannot be distinguished from a
deliberate relative path. Recreate those records from their source.
