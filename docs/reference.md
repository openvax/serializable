# API reference

The two base classes, the module-level helpers for containers, and the
keyword-alias helper used for migrations.

## Choose a base class

Use the dataclass mixin to preserve dataclass-generated methods. The original
base class supplies its own constructor-field introspection and object methods.

::: serializable.DataclassSerializable

::: serializable.Serializable

## Serialize supported values

The helpers also work with containers. The serializable representation records
Python types; the plain field dictionary and JSON string have different roles.

::: serializable.to_dict

::: serializable.to_json

::: serializable.from_json

::: serializable.to_serializable_repr

::: serializable.from_serializable_repr

## Migrate field names

::: serializable.keyword_aliases.apply_keyword_aliases

## Recover path data

::: serializable.repair_json_paths
