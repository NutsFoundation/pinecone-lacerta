import asyncio
from contextlib import suppress


class DisconnectProxy:
    """Byte-transparent TCP gate. No mocked gRPC responses or SDK callbacks."""

    def __init__(self, host: str, port: int) -> None:
        self.target = (host, port)
        self.server: asyncio.Server | None = None
        self.port = 0
        self.enabled = True
        self.accepted = 0
        self.rejected = 0
        self.errors: list[str] = []
        self._tasks: set[asyncio.Task] = set()
        self._writers: set[asyncio.StreamWriter] = set()

    @property
    def active_connections(self) -> int:
        return len(self._tasks)

    async def start(self) -> None:
        self.server = await asyncio.start_server(self._accept, "127.0.0.1", 0)
        self.port = self.server.sockets[0].getsockname()[1]

    def _accept(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        if not self.enabled:
            self.rejected += 1
            writer.transport.abort()
            return
        self.accepted += 1
        self._writers.add(writer)
        task = asyncio.create_task(self._relay(reader, writer), name="devil:tcp-relay")
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _relay(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        upstream = None
        pumps = []
        try:
            upstream_reader, upstream = await asyncio.wait_for(asyncio.open_connection(*self.target), 5)
            self._writers.add(upstream)
            pumps = [asyncio.create_task(self._pump(reader, upstream)),
                     asyncio.create_task(self._pump(upstream_reader, writer))]
            done, _ = await asyncio.wait(pumps, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                task.result()
        except (ConnectionError, OSError):
            pass
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            self.errors.append(repr(exc))
        finally:
            for task in pumps:
                task.cancel()
            await asyncio.gather(*pumps, return_exceptions=True)
            for stream in (writer, upstream):
                if stream is not None:
                    self._writers.discard(stream)
                    stream.close()
                    with suppress(ConnectionError, OSError, asyncio.TimeoutError):
                        await asyncio.wait_for(stream.wait_closed(), 2)

    @staticmethod
    async def _pump(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        while data := await reader.read(65536):
            writer.write(data)
            await writer.drain()

    async def disconnect(self) -> None:
        self.enabled = False
        for writer in tuple(self._writers):
            writer.transport.abort()
        tasks = tuple(self._tasks)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    def restore(self) -> None:
        self.enabled = True

    async def close(self) -> None:
        if self.server is not None:
            self.server.close()
            await self.server.wait_closed()
        await self.disconnect()
