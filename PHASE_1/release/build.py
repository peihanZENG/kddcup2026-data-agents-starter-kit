"""Run with the locked Windows x64 uv environment from PHASE_1."""

import hashlib
import platform
import sys
import zipfile
from pathlib import Path

base = Path(sys.base_prefix)
packages = Path(sys.prefix) / "Lib/site-packages"
if (
    sys.version_info[:3] != (3, 10, 18)
    or platform.machine().lower() != "amd64"
    or sys.platform != "win32"
    or sys.prefix == sys.base_prefix
):
    raise SystemExit("Use the uv CPython 3.10.18 x64 Windows virtual environment")


def files():
    for f in (
        "README.md",
        "uv.lock",
        "pyproject.toml",
        "dabench.py",
        "run.cmd",
        "configs/react_baseline.example.yaml",
        "release/smoke.py",
        "release/compare.py",
        "release/holdout.py",
        "release/contrasts23.py",
        "release/history_cost.py",
    ):
        yield Path(f), f
    for folder in ("src", "experiments"):
        for p in sorted(Path(folder).rglob("*.py")):
            yield p, p.as_posix()
    for p in sorted(base.rglob("*")):
        rel = p.relative_to(base)
        if (
            rel.parts[0] not in {"DLLs", "Lib", "tcl"}
            and p.name not in {"python.exe", "python310.dll", "python3.dll", "LICENSE.txt"}
            and not p.name.startswith("vcruntime")
        ):
            continue
        if "site-packages" not in rel.parts:
            yield p, "runtime/" + rel.as_posix()
    for p in sorted(packages.rglob("*")):
        rel = p.relative_to(packages)
        if rel.parts[0].startswith(
            ("data_agent_baseline-", "_virtualenv", "_editable_")
        ) or p.name in {"direct_url.json", "uv_cache.json", "uv_build.json"}:
            continue
        yield p, "runtime/Lib/site-packages/" + rel.as_posix()


def build(output):
    hashes = []
    with zipfile.ZipFile(output, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=5) as archive:
        for p, dest in files():
            if not p.is_file() or "__pycache__" in p.parts or p.suffix in {".pyc", ".whl", ".pyo"}:
                continue
            if p.is_symlink() or ".local.yaml" in dest or p.name == ".env":
                raise ValueError(p)
            data = p.read_bytes()
            hashes.append(hashlib.sha256(data).hexdigest() + "  " + dest)
            archive.writestr(dest, data)
        archive.writestr("SHA256SUMS", "\n".join(hashes) + "\n")
    print(len(hashes), "files", output.stat().st_size, "bytes")


if __name__ == "__main__":
    build(Path(sys.argv[1]))
