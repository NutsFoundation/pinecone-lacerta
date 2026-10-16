import logging

from odin.proc.settings import TracerConfig


class ProcessorTracer:
    """Own only this processor's handlers; never configure the host's root logger."""

    def __init__(self, name: str, config: TracerConfig) -> None:
        self.logger = logging.Logger(name, level=logging.INFO)
        self.config = config
        self._handlers: list[logging.Handler] = []

    def start(self) -> None:
        if self._handlers:
            return
        try:
            if self.config.console_trace:
                self._handlers.append(logging.StreamHandler())
            for path, level in ((self.config.info_path, logging.INFO), (self.config.error_path, logging.ERROR)):
                if path is not None:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    handler = logging.FileHandler(path, encoding="utf-8")
                    handler.setLevel(level)
                    self._handlers.append(handler)
            if not self._handlers:
                self._handlers.append(logging.NullHandler())
            for handler in self._handlers:
                handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s"))
                self.logger.addHandler(handler)
        except OSError:
            self.close()
            raise

    def close(self) -> None:
        for handler in self._handlers:
            self.logger.removeHandler(handler)
            handler.close()
        self._handlers.clear()
