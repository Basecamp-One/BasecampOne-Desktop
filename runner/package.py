"""Model packages (.bcmodel) for the native runner: the reader of src/model-package.js, same rules.

Layout: 8 bytes "BCMODEL\n", little-endian uint32 header length, header (UTF-8 JSON), payload; the header's `files`
says where each file is ({offset, bytes, sha256}). A newer `format` than this reader knows is refused; anything a model
needs is in `requires` and must be in FEATURES. The optional `model_f16` file (the fp16-safe graph,
runner/tools/fp16_safe.py) is used on the GPU when present; without it the runner runs the fp32 graph.
"""
import hashlib
import json
import re
import struct

MAGIC = b"BCMODEL\n"
FORMAT = 1
FEATURES = {"sampler-edm-heun-1", "pack-1", "pack-2", "map-none", "map-minmax-v1"}   # = src/model-package.js FEATURES


class PackageError(Exception):
    pass


def read_package(data):
    """data: the whole file (bytes). Returns (header, model bytes, fp16 model bytes or None)."""
    if len(data) < 12 or data[:8] != MAGIC:
        raise PackageError("This is not a Basecamp One model file.")
    (length,) = struct.unpack("<I", data[8:12])
    if 12 + length > len(data):
        raise PackageError("The model file is incomplete.")
    try:
        header = json.loads(data[12:12 + length].decode("utf-8"))
    except ValueError:
        raise PackageError("The model file is damaged.") from None
    fmt = header.get("format")
    if not isinstance(fmt, int) or fmt < 1:
        raise PackageError("The model file is damaged.")
    if fmt > FORMAT:
        raise PackageError(f"This model needs a newer version of Basecamp One (model file format {fmt}; this version "
                           f"reads up to {FORMAT}). Update the app.")
    missing = [f for f in header.get("requires", []) if f not in FEATURES]
    if missing:
        raise PackageError(f"This model needs a newer version of Basecamp One (missing: {', '.join(missing)}). "
                           f"Update the app.")
    files = header.get("files") or {}
    if not re.fullmatch(r"[a-z0-9-]+", str(header.get("id", ""))) or not isinstance(header.get("version"), int) \
            or not header.get("card") or "model" not in files:
        raise PackageError("The model file is damaged (incomplete description).")
    payload = 12 + length

    def part(name):
        spec = files[name]
        start, end = payload + spec["offset"], payload + spec["offset"] + spec["bytes"]
        if end > len(data):
            raise PackageError("The model file is incomplete.")
        chunk = data[start:end]
        if hashlib.sha256(chunk).hexdigest() != spec["sha256"]:
            raise PackageError("The model file is damaged (checksum mismatch).")
        return chunk

    return header, part("model"), (part("model_f16") if "model_f16" in files else None)


def package_key(header):
    """The key a model is known by (src/model-package.js importedKey): id, version, start of the weights' checksum."""
    return f"{header['id']}-v{header['version']}-{header['files']['model']['sha256'][:8]}"
