class ControlProtocolError(RuntimeError):
    """The control peer returned a frame inconsistent with this session."""


class ProcessorRejectedError(RuntimeError):
    """The central server explicitly rejected this processor permanently."""
