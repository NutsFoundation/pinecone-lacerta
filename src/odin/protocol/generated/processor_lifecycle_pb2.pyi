from google.protobuf.internal import containers as _containers
from google.protobuf import descriptor as _descriptor
from google.protobuf import message as _message
from collections.abc import Mapping as _Mapping
from typing import ClassVar as _ClassVar, Optional as _Optional

DESCRIPTOR: _descriptor.FileDescriptor

class RegimentJoinRequest(_message.Message):
    __slots__ = ("node_name", "client_id", "metadata")
    class MetadataEntry(_message.Message):
        __slots__ = ("key", "value")
        KEY_FIELD_NUMBER: _ClassVar[int]
        VALUE_FIELD_NUMBER: _ClassVar[int]
        key: str
        value: str
        def __init__(self, key: _Optional[str] = ..., value: _Optional[str] = ...) -> None: ...
    NODE_NAME_FIELD_NUMBER: _ClassVar[int]
    CLIENT_ID_FIELD_NUMBER: _ClassVar[int]
    METADATA_FIELD_NUMBER: _ClassVar[int]
    node_name: str
    client_id: int
    metadata: _containers.ScalarMap[str, str]
    def __init__(self, node_name: _Optional[str] = ..., client_id: _Optional[int] = ..., metadata: _Optional[_Mapping[str, str]] = ...) -> None: ...

class RegimentJoinResponse(_message.Message):
    __slots__ = ("guid", "name", "cluster_path", "cluster_name", "control_client_id", "priority", "queue_name", "queue_max_capacity", "queue_min_capacity", "queue_runtime_instance_capacity", "error_msg")
    GUID_FIELD_NUMBER: _ClassVar[int]
    NAME_FIELD_NUMBER: _ClassVar[int]
    CLUSTER_PATH_FIELD_NUMBER: _ClassVar[int]
    CLUSTER_NAME_FIELD_NUMBER: _ClassVar[int]
    CONTROL_CLIENT_ID_FIELD_NUMBER: _ClassVar[int]
    PRIORITY_FIELD_NUMBER: _ClassVar[int]
    QUEUE_NAME_FIELD_NUMBER: _ClassVar[int]
    QUEUE_MAX_CAPACITY_FIELD_NUMBER: _ClassVar[int]
    QUEUE_MIN_CAPACITY_FIELD_NUMBER: _ClassVar[int]
    QUEUE_RUNTIME_INSTANCE_CAPACITY_FIELD_NUMBER: _ClassVar[int]
    ERROR_MSG_FIELD_NUMBER: _ClassVar[int]
    guid: str
    name: str
    cluster_path: str
    cluster_name: str
    control_client_id: int
    priority: int
    queue_name: str
    queue_max_capacity: int
    queue_min_capacity: int
    queue_runtime_instance_capacity: int
    error_msg: str
    def __init__(self, guid: _Optional[str] = ..., name: _Optional[str] = ..., cluster_path: _Optional[str] = ..., cluster_name: _Optional[str] = ..., control_client_id: _Optional[int] = ..., priority: _Optional[int] = ..., queue_name: _Optional[str] = ..., queue_max_capacity: _Optional[int] = ..., queue_min_capacity: _Optional[int] = ..., queue_runtime_instance_capacity: _Optional[int] = ..., error_msg: _Optional[str] = ...) -> None: ...
