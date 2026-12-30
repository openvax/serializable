#!/usr/bin/env bash
# Install exactly the artifact under review. Never import from either source tree.
set -euo pipefail
if [[ $# != 1 || ! -f "$1" || "$1" != *.whl ]]; then
    echo "Usage: $0 path/to/serializable-*.whl" >&2
    exit 2
fi
work="$(mktemp -d)"
trap 'rm -rf -- "$work"' EXIT
"${PYTHON:-python3}" -I -m venv "$work/env"
python="$work/env/bin/python"
"$python" -I -m pip install --disable-pip-version-check --no-index "$1"
"$python" -I -m pip check
cd "$work"
"$python" -I - <<'PY'
from importlib.metadata import distribution
from pathlib import Path

import serializable

dist = distribution("serializable")
source = Path(serializable.__file__).resolve()
if not any(Path(str(item.locate())).resolve() == source for item in dist.files or ()):
    raise RuntimeError(f"{source} is not owned by the installed distribution")
if serializable.__version__ != dist.version:
    raise RuntimeError(f"Import reports {serializable.__version__}, metadata reports {dist.version}")

value = {"items": [1, None, "café"], "active": True}
if serializable.from_json(serializable.to_json(value)) != value:
    raise RuntimeError("Installed JSON round trip failed")
print(f"Verified {dist.name} {dist.version} at {source}")
PY
