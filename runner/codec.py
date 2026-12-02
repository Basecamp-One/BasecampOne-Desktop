"""Frames between the page and the runner: the other side of src/engine/runner-engine.js.

uint32 LE header length | UTF-8 JSON header | bytes. Binary fields are in the bytes and replaced in the header by
{"$bin": [offset, length, kind]}, kind "f32" (Float32Array <-> float32 numpy array) or "u8" (bytes).
"""
import json
import struct

import numpy as np


def decode(frame):
    (length,) = struct.unpack("<I", frame[:4])
    header = json.loads(frame[4:4 + length].decode("utf-8"))
    body = memoryview(frame)[4 + length:]
    for key, value in list(header.items()):
        if isinstance(value, dict) and isinstance(value.get("$bin"), list):
            offset, size, kind = value["$bin"]
            chunk = bytes(body[offset:offset + size])
            header[key] = np.frombuffer(chunk, "<f4").copy() if kind == "f32" else chunk
    return header


def encode(message):
    header, parts, offset = {}, [], 0
    for key, value in message.items():
        if isinstance(value, np.ndarray):
            data, kind = np.ascontiguousarray(value, "<f4").tobytes(), "f32"
        elif isinstance(value, (bytes, bytearray, memoryview)):
            data, kind = bytes(value), "u8"
        else:
            header[key] = value
            continue
        header[key] = {"$bin": [offset, len(data), kind]}
        parts.append(data)
        offset += len(data)
    head = json.dumps(header).encode("utf-8")
    return struct.pack("<I", len(head)) + head + b"".join(parts)
