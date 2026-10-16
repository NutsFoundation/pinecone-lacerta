import asyncio
import json
import socket
import struct


MAX_MESSAGE = 1024 * 1024
VERSION = 1


def encode(message: dict) -> bytes:
    payload = json.dumps(message, allow_nan=False, ensure_ascii=True).encode("utf-8")
    if len(payload) > MAX_MESSAGE:
        raise ValueError("Worker message exceeds limit")
    return struct.pack("!I", len(payload)) + payload


def decode(payload: bytes) -> dict:
    message = json.loads(payload)
    if not isinstance(message, dict):
        raise ValueError("Worker message must be an object")
    return message


async def receive(reader: asyncio.StreamReader) -> dict:
    size = struct.unpack("!I", await reader.readexactly(4))[0]
    if not 0 < size <= MAX_MESSAGE:
        raise ValueError("Invalid worker message length")
    return decode(await reader.readexactly(size))


def receive_blocking(connection: socket.socket) -> dict:
    def exact(size: int) -> bytes:
        chunks = bytearray()
        while len(chunks) < size:
            chunk = connection.recv(size - len(chunks))
            if not chunk:
                raise EOFError("Artifact parent disconnected")
            chunks.extend(chunk)
        return bytes(chunks)
    size = struct.unpack("!I", exact(4))[0]
    if not 0 < size <= MAX_MESSAGE:
        raise ValueError("Invalid worker message length")
    return decode(exact(size))
