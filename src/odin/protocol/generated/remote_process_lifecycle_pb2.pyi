from google.protobuf.internal import containers as _containers
from google.protobuf.internal import enum_type_wrapper as _enum_type_wrapper
from google.protobuf import descriptor as _descriptor
from google.protobuf import message as _message
from collections.abc import Iterable as _Iterable, Mapping as _Mapping
from typing import ClassVar as _ClassVar, Optional as _Optional, Union as _Union

DESCRIPTOR: _descriptor.FileDescriptor

class RemoteProcessControlFrameType(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
    __slots__ = ()
    REMOTE_PROCESS_CONTROL_FRAME_TYPE_UNSPECIFIED: _ClassVar[RemoteProcessControlFrameType]
    CLIENT_MUSTER: _ClassVar[RemoteProcessControlFrameType]
    CLIENT_READY: _ClassVar[RemoteProcessControlFrameType]
    CREATE_REMOTE_PROCESS: _ClassVar[RemoteProcessControlFrameType]
    VITALIZE_REMOTE_PROCESS: _ClassVar[RemoteProcessControlFrameType]
    START_REMOTE_PROCESS: _ClassVar[RemoteProcessControlFrameType]
    QUERY_PROCESS_RUNTIME_META: _ClassVar[RemoteProcessControlFrameType]
    HAS_OWN_PROCESS: _ClassVar[RemoteProcessControlFrameType]
    CONTAIN_PROCESS: _ClassVar[RemoteProcessControlFrameType]
    SIGNAL_REMOTE_PROCESS: _ClassVar[RemoteProcessControlFrameType]
    COMMAND_RESULT: _ClassVar[RemoteProcessControlFrameType]
    PROCESS_CREATED: _ClassVar[RemoteProcessControlFrameType]
    PROCESS_TERMINATED: _ClassVar[RemoteProcessControlFrameType]
    PROCESS_RUNTIME_META: _ClassVar[RemoteProcessControlFrameType]
    HEARTBEAT: _ClassVar[RemoteProcessControlFrameType]
    APOPTOSIS: _ClassVar[RemoteProcessControlFrameType]
    ERROR: _ClassVar[RemoteProcessControlFrameType]
REMOTE_PROCESS_CONTROL_FRAME_TYPE_UNSPECIFIED: RemoteProcessControlFrameType
CLIENT_MUSTER: RemoteProcessControlFrameType
CLIENT_READY: RemoteProcessControlFrameType
CREATE_REMOTE_PROCESS: RemoteProcessControlFrameType
VITALIZE_REMOTE_PROCESS: RemoteProcessControlFrameType
START_REMOTE_PROCESS: RemoteProcessControlFrameType
QUERY_PROCESS_RUNTIME_META: RemoteProcessControlFrameType
HAS_OWN_PROCESS: RemoteProcessControlFrameType
CONTAIN_PROCESS: RemoteProcessControlFrameType
SIGNAL_REMOTE_PROCESS: RemoteProcessControlFrameType
COMMAND_RESULT: RemoteProcessControlFrameType
PROCESS_CREATED: RemoteProcessControlFrameType
PROCESS_TERMINATED: RemoteProcessControlFrameType
PROCESS_RUNTIME_META: RemoteProcessControlFrameType
HEARTBEAT: RemoteProcessControlFrameType
APOPTOSIS: RemoteProcessControlFrameType
ERROR: RemoteProcessControlFrameType

class RemoteProcessControlFrame(_message.Message):
    __slots__ = ("frame_guid", "correlation_guid", "client_id", "frame_type", "create_time_millis", "client_muster", "client_ready", "uprocess_mirror", "process_id", "process_runtime_meta", "command_result", "error", "heartbeat", "process_signal")
    FRAME_GUID_FIELD_NUMBER: _ClassVar[int]
    CORRELATION_GUID_FIELD_NUMBER: _ClassVar[int]
    CLIENT_ID_FIELD_NUMBER: _ClassVar[int]
    FRAME_TYPE_FIELD_NUMBER: _ClassVar[int]
    CREATE_TIME_MILLIS_FIELD_NUMBER: _ClassVar[int]
    CLIENT_MUSTER_FIELD_NUMBER: _ClassVar[int]
    CLIENT_READY_FIELD_NUMBER: _ClassVar[int]
    UPROCESS_MIRROR_FIELD_NUMBER: _ClassVar[int]
    PROCESS_ID_FIELD_NUMBER: _ClassVar[int]
    PROCESS_RUNTIME_META_FIELD_NUMBER: _ClassVar[int]
    COMMAND_RESULT_FIELD_NUMBER: _ClassVar[int]
    ERROR_FIELD_NUMBER: _ClassVar[int]
    HEARTBEAT_FIELD_NUMBER: _ClassVar[int]
    PROCESS_SIGNAL_FIELD_NUMBER: _ClassVar[int]
    frame_guid: str
    correlation_guid: str
    client_id: int
    frame_type: RemoteProcessControlFrameType
    create_time_millis: int
    client_muster: ClientMuster
    client_ready: ClientReady
    uprocess_mirror: UProcessMirror
    process_id: ProcessId
    process_runtime_meta: ProcessRuntimeMeta
    command_result: CommandResult
    error: ErrorFrame
    heartbeat: HeartbeatFrame
    process_signal: ProcessSignal
    def __init__(self, frame_guid: _Optional[str] = ..., correlation_guid: _Optional[str] = ..., client_id: _Optional[int] = ..., frame_type: _Optional[_Union[RemoteProcessControlFrameType, str]] = ..., create_time_millis: _Optional[int] = ..., client_muster: _Optional[_Union[ClientMuster, _Mapping]] = ..., client_ready: _Optional[_Union[ClientReady, _Mapping]] = ..., uprocess_mirror: _Optional[_Union[UProcessMirror, _Mapping]] = ..., process_id: _Optional[_Union[ProcessId, _Mapping]] = ..., process_runtime_meta: _Optional[_Union[ProcessRuntimeMeta, _Mapping]] = ..., command_result: _Optional[_Union[CommandResult, _Mapping]] = ..., error: _Optional[_Union[ErrorFrame, _Mapping]] = ..., heartbeat: _Optional[_Union[HeartbeatFrame, _Mapping]] = ..., process_signal: _Optional[_Union[ProcessSignal, _Mapping]] = ...) -> None: ...

class ClientMuster(_message.Message):
    __slots__ = ("client_id", "client_guid", "client_path", "host", "runtime", "metadata")
    class MetadataEntry(_message.Message):
        __slots__ = ("key", "value")
        KEY_FIELD_NUMBER: _ClassVar[int]
        VALUE_FIELD_NUMBER: _ClassVar[int]
        key: str
        value: str
        def __init__(self, key: _Optional[str] = ..., value: _Optional[str] = ...) -> None: ...
    CLIENT_ID_FIELD_NUMBER: _ClassVar[int]
    CLIENT_GUID_FIELD_NUMBER: _ClassVar[int]
    CLIENT_PATH_FIELD_NUMBER: _ClassVar[int]
    HOST_FIELD_NUMBER: _ClassVar[int]
    RUNTIME_FIELD_NUMBER: _ClassVar[int]
    METADATA_FIELD_NUMBER: _ClassVar[int]
    client_id: int
    client_guid: str
    client_path: str
    host: str
    runtime: str
    metadata: _containers.ScalarMap[str, str]
    def __init__(self, client_id: _Optional[int] = ..., client_guid: _Optional[str] = ..., client_path: _Optional[str] = ..., host: _Optional[str] = ..., runtime: _Optional[str] = ..., metadata: _Optional[_Mapping[str, str]] = ...) -> None: ...

class ClientReady(_message.Message):
    __slots__ = ("client_id", "session_guid")
    CLIENT_ID_FIELD_NUMBER: _ClassVar[int]
    SESSION_GUID_FIELD_NUMBER: _ClassVar[int]
    client_id: int
    session_guid: str
    def __init__(self, client_id: _Optional[int] = ..., session_guid: _Optional[str] = ...) -> None: ...

class UProcessMirror(_message.Message):
    __slots__ = ("pid", "process_name", "image_path", "working_directory", "arguments", "environment")
    class EnvironmentEntry(_message.Message):
        __slots__ = ("key", "value")
        KEY_FIELD_NUMBER: _ClassVar[int]
        VALUE_FIELD_NUMBER: _ClassVar[int]
        key: str
        value: str
        def __init__(self, key: _Optional[str] = ..., value: _Optional[str] = ...) -> None: ...
    PID_FIELD_NUMBER: _ClassVar[int]
    PROCESS_NAME_FIELD_NUMBER: _ClassVar[int]
    IMAGE_PATH_FIELD_NUMBER: _ClassVar[int]
    WORKING_DIRECTORY_FIELD_NUMBER: _ClassVar[int]
    ARGUMENTS_FIELD_NUMBER: _ClassVar[int]
    ENVIRONMENT_FIELD_NUMBER: _ClassVar[int]
    pid: str
    process_name: str
    image_path: str
    working_directory: str
    arguments: _containers.RepeatedScalarFieldContainer[str]
    environment: _containers.ScalarMap[str, str]
    def __init__(self, pid: _Optional[str] = ..., process_name: _Optional[str] = ..., image_path: _Optional[str] = ..., working_directory: _Optional[str] = ..., arguments: _Optional[_Iterable[str]] = ..., environment: _Optional[_Mapping[str, str]] = ...) -> None: ...

class ProcessId(_message.Message):
    __slots__ = ("pid",)
    PID_FIELD_NUMBER: _ClassVar[int]
    pid: str
    def __init__(self, pid: _Optional[str] = ...) -> None: ...

class ProcessSignal(_message.Message):
    __slots__ = ("pid", "signal", "grace_timeout_millis", "reason")
    PID_FIELD_NUMBER: _ClassVar[int]
    SIGNAL_FIELD_NUMBER: _ClassVar[int]
    GRACE_TIMEOUT_MILLIS_FIELD_NUMBER: _ClassVar[int]
    REASON_FIELD_NUMBER: _ClassVar[int]
    pid: str
    signal: str
    grace_timeout_millis: int
    reason: str
    def __init__(self, pid: _Optional[str] = ..., signal: _Optional[str] = ..., grace_timeout_millis: _Optional[int] = ..., reason: _Optional[str] = ...) -> None: ...

class ProcessRuntimeMeta(_message.Message):
    __slots__ = ("pid", "status", "start_time_millis", "finish_time_millis", "exit_code", "message", "termination_status")
    PID_FIELD_NUMBER: _ClassVar[int]
    STATUS_FIELD_NUMBER: _ClassVar[int]
    START_TIME_MILLIS_FIELD_NUMBER: _ClassVar[int]
    FINISH_TIME_MILLIS_FIELD_NUMBER: _ClassVar[int]
    EXIT_CODE_FIELD_NUMBER: _ClassVar[int]
    MESSAGE_FIELD_NUMBER: _ClassVar[int]
    TERMINATION_STATUS_FIELD_NUMBER: _ClassVar[int]
    pid: str
    status: str
    start_time_millis: int
    finish_time_millis: int
    exit_code: int
    message: str
    termination_status: str
    def __init__(self, pid: _Optional[str] = ..., status: _Optional[str] = ..., start_time_millis: _Optional[int] = ..., finish_time_millis: _Optional[int] = ..., exit_code: _Optional[int] = ..., message: _Optional[str] = ..., termination_status: _Optional[str] = ...) -> None: ...

class CommandResult(_message.Message):
    __slots__ = ("success", "message", "process_runtime_meta")
    SUCCESS_FIELD_NUMBER: _ClassVar[int]
    MESSAGE_FIELD_NUMBER: _ClassVar[int]
    PROCESS_RUNTIME_META_FIELD_NUMBER: _ClassVar[int]
    success: bool
    message: str
    process_runtime_meta: ProcessRuntimeMeta
    def __init__(self, success: bool = ..., message: _Optional[str] = ..., process_runtime_meta: _Optional[_Union[ProcessRuntimeMeta, _Mapping]] = ...) -> None: ...

class HeartbeatFrame(_message.Message):
    __slots__ = ("timestamp_millis", "status")
    TIMESTAMP_MILLIS_FIELD_NUMBER: _ClassVar[int]
    STATUS_FIELD_NUMBER: _ClassVar[int]
    timestamp_millis: int
    status: str
    def __init__(self, timestamp_millis: _Optional[int] = ..., status: _Optional[str] = ...) -> None: ...

class ErrorFrame(_message.Message):
    __slots__ = ("error_code", "message")
    ERROR_CODE_FIELD_NUMBER: _ClassVar[int]
    MESSAGE_FIELD_NUMBER: _ClassVar[int]
    error_code: str
    message: str
    def __init__(self, error_code: _Optional[str] = ..., message: _Optional[str] = ...) -> None: ...
