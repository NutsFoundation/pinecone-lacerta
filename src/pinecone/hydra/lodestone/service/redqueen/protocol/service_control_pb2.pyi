from google.protobuf.internal import containers as _containers
from google.protobuf.internal import enum_type_wrapper as _enum_type_wrapper
from google.protobuf import descriptor as _descriptor
from google.protobuf import message as _message
from collections.abc import Iterable as _Iterable, Mapping as _Mapping
from typing import ClassVar as _ClassVar, Optional as _Optional, Union as _Union

DESCRIPTOR: _descriptor.FileDescriptor

class ServiceControlFrameType(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
    __slots__ = ()
    UNKNOWN: _ClassVar[ServiceControlFrameType]
    CLIENT_MUSTER: _ClassVar[ServiceControlFrameType]
    CLIENT_READY: _ClassVar[ServiceControlFrameType]
    REGISTER_SERVICE: _ClassVar[ServiceControlFrameType]
    REGISTER_ACCEPTED: _ClassVar[ServiceControlFrameType]
    HEARTBEAT: _ClassVar[ServiceControlFrameType]
    DEREGISTER: _ClassVar[ServiceControlFrameType]
    DEREGISTERED: _ClassVar[ServiceControlFrameType]
    SHUTDOWN_SERVICE: _ClassVar[ServiceControlFrameType]
    SHUTDOWN_ACCEPTED: _ClassVar[ServiceControlFrameType]
    ERROR: _ClassVar[ServiceControlFrameType]
UNKNOWN: ServiceControlFrameType
CLIENT_MUSTER: ServiceControlFrameType
CLIENT_READY: ServiceControlFrameType
REGISTER_SERVICE: ServiceControlFrameType
REGISTER_ACCEPTED: ServiceControlFrameType
HEARTBEAT: ServiceControlFrameType
DEREGISTER: ServiceControlFrameType
DEREGISTERED: ServiceControlFrameType
SHUTDOWN_SERVICE: ServiceControlFrameType
SHUTDOWN_ACCEPTED: ServiceControlFrameType
ERROR: ServiceControlFrameType

class ServiceControlFrame(_message.Message):
    __slots__ = ("frameGuid", "correlationGuid", "clientId", "sessionGuid", "createTimeMillis", "frameType", "clientMuster", "clientReady", "registerService", "registerAccepted", "heartbeat", "deregister", "deregistered", "shutdownService", "shutdownAccepted", "error")
    FRAMEGUID_FIELD_NUMBER: _ClassVar[int]
    CORRELATIONGUID_FIELD_NUMBER: _ClassVar[int]
    CLIENTID_FIELD_NUMBER: _ClassVar[int]
    SESSIONGUID_FIELD_NUMBER: _ClassVar[int]
    CREATETIMEMILLIS_FIELD_NUMBER: _ClassVar[int]
    FRAMETYPE_FIELD_NUMBER: _ClassVar[int]
    CLIENTMUSTER_FIELD_NUMBER: _ClassVar[int]
    CLIENTREADY_FIELD_NUMBER: _ClassVar[int]
    REGISTERSERVICE_FIELD_NUMBER: _ClassVar[int]
    REGISTERACCEPTED_FIELD_NUMBER: _ClassVar[int]
    HEARTBEAT_FIELD_NUMBER: _ClassVar[int]
    DEREGISTER_FIELD_NUMBER: _ClassVar[int]
    DEREGISTERED_FIELD_NUMBER: _ClassVar[int]
    SHUTDOWNSERVICE_FIELD_NUMBER: _ClassVar[int]
    SHUTDOWNACCEPTED_FIELD_NUMBER: _ClassVar[int]
    ERROR_FIELD_NUMBER: _ClassVar[int]
    frameGuid: str
    correlationGuid: str
    clientId: int
    sessionGuid: str
    createTimeMillis: int
    frameType: ServiceControlFrameType
    clientMuster: ClientMuster
    clientReady: ClientReady
    registerService: RegisterServiceCommand
    registerAccepted: RegisterServiceAccepted
    heartbeat: Heartbeat
    deregister: DeregisterCommand
    deregistered: Deregistered
    shutdownService: ShutdownServiceCommand
    shutdownAccepted: ShutdownServiceAccepted
    error: ErrorFrame
    def __init__(self, frameGuid: _Optional[str] = ..., correlationGuid: _Optional[str] = ..., clientId: _Optional[int] = ..., sessionGuid: _Optional[str] = ..., createTimeMillis: _Optional[int] = ..., frameType: _Optional[_Union[ServiceControlFrameType, str]] = ..., clientMuster: _Optional[_Union[ClientMuster, _Mapping]] = ..., clientReady: _Optional[_Union[ClientReady, _Mapping]] = ..., registerService: _Optional[_Union[RegisterServiceCommand, _Mapping]] = ..., registerAccepted: _Optional[_Union[RegisterServiceAccepted, _Mapping]] = ..., heartbeat: _Optional[_Union[Heartbeat, _Mapping]] = ..., deregister: _Optional[_Union[DeregisterCommand, _Mapping]] = ..., deregistered: _Optional[_Union[Deregistered, _Mapping]] = ..., shutdownService: _Optional[_Union[ShutdownServiceCommand, _Mapping]] = ..., shutdownAccepted: _Optional[_Union[ShutdownServiceAccepted, _Mapping]] = ..., error: _Optional[_Union[ErrorFrame, _Mapping]] = ...) -> None: ...

class ClientMuster(_message.Message):
    __slots__ = ("clientId", "clientName", "transportVersion", "attributes")
    class AttributesEntry(_message.Message):
        __slots__ = ("key", "value")
        KEY_FIELD_NUMBER: _ClassVar[int]
        VALUE_FIELD_NUMBER: _ClassVar[int]
        key: str
        value: str
        def __init__(self, key: _Optional[str] = ..., value: _Optional[str] = ...) -> None: ...
    CLIENTID_FIELD_NUMBER: _ClassVar[int]
    CLIENTNAME_FIELD_NUMBER: _ClassVar[int]
    TRANSPORTVERSION_FIELD_NUMBER: _ClassVar[int]
    ATTRIBUTES_FIELD_NUMBER: _ClassVar[int]
    clientId: int
    clientName: str
    transportVersion: str
    attributes: _containers.ScalarMap[str, str]
    def __init__(self, clientId: _Optional[int] = ..., clientName: _Optional[str] = ..., transportVersion: _Optional[str] = ..., attributes: _Optional[_Mapping[str, str]] = ...) -> None: ...

class ClientReady(_message.Message):
    __slots__ = ("clientId", "sessionGuid", "remoteAddress", "serverTimeMillis")
    CLIENTID_FIELD_NUMBER: _ClassVar[int]
    SESSIONGUID_FIELD_NUMBER: _ClassVar[int]
    REMOTEADDRESS_FIELD_NUMBER: _ClassVar[int]
    SERVERTIMEMILLIS_FIELD_NUMBER: _ClassVar[int]
    clientId: int
    sessionGuid: str
    remoteAddress: str
    serverTimeMillis: int
    def __init__(self, clientId: _Optional[int] = ..., sessionGuid: _Optional[str] = ..., remoteAddress: _Optional[str] = ..., serverTimeMillis: _Optional[int] = ...) -> None: ...

class RegisterServiceCommand(_message.Message):
    __slots__ = ("serviceGuid", "deployGuid", "endpointProtocol", "endpointHost", "endpointPort", "endpointPath", "endpointAddress", "version", "zone", "weight", "tags", "metadataJson", "heartbeatIntervalMillis", "leaseTimeoutMillis", "instanceGuid", "runtimeNodeId", "runtimeNodeAlias", "runtimeNodeMetadataJson")
    SERVICEGUID_FIELD_NUMBER: _ClassVar[int]
    DEPLOYGUID_FIELD_NUMBER: _ClassVar[int]
    ENDPOINTPROTOCOL_FIELD_NUMBER: _ClassVar[int]
    ENDPOINTHOST_FIELD_NUMBER: _ClassVar[int]
    ENDPOINTPORT_FIELD_NUMBER: _ClassVar[int]
    ENDPOINTPATH_FIELD_NUMBER: _ClassVar[int]
    ENDPOINTADDRESS_FIELD_NUMBER: _ClassVar[int]
    VERSION_FIELD_NUMBER: _ClassVar[int]
    ZONE_FIELD_NUMBER: _ClassVar[int]
    WEIGHT_FIELD_NUMBER: _ClassVar[int]
    TAGS_FIELD_NUMBER: _ClassVar[int]
    METADATAJSON_FIELD_NUMBER: _ClassVar[int]
    HEARTBEATINTERVALMILLIS_FIELD_NUMBER: _ClassVar[int]
    LEASETIMEOUTMILLIS_FIELD_NUMBER: _ClassVar[int]
    INSTANCEGUID_FIELD_NUMBER: _ClassVar[int]
    RUNTIMENODEID_FIELD_NUMBER: _ClassVar[int]
    RUNTIMENODEALIAS_FIELD_NUMBER: _ClassVar[int]
    RUNTIMENODEMETADATAJSON_FIELD_NUMBER: _ClassVar[int]
    serviceGuid: str
    deployGuid: str
    endpointProtocol: str
    endpointHost: str
    endpointPort: int
    endpointPath: str
    endpointAddress: str
    version: str
    zone: str
    weight: int
    tags: _containers.RepeatedScalarFieldContainer[str]
    metadataJson: str
    heartbeatIntervalMillis: int
    leaseTimeoutMillis: int
    instanceGuid: str
    runtimeNodeId: str
    runtimeNodeAlias: str
    runtimeNodeMetadataJson: str
    def __init__(self, serviceGuid: _Optional[str] = ..., deployGuid: _Optional[str] = ..., endpointProtocol: _Optional[str] = ..., endpointHost: _Optional[str] = ..., endpointPort: _Optional[int] = ..., endpointPath: _Optional[str] = ..., endpointAddress: _Optional[str] = ..., version: _Optional[str] = ..., zone: _Optional[str] = ..., weight: _Optional[int] = ..., tags: _Optional[_Iterable[str]] = ..., metadataJson: _Optional[str] = ..., heartbeatIntervalMillis: _Optional[int] = ..., leaseTimeoutMillis: _Optional[int] = ..., instanceGuid: _Optional[str] = ..., runtimeNodeId: _Optional[str] = ..., runtimeNodeAlias: _Optional[str] = ..., runtimeNodeMetadataJson: _Optional[str] = ...) -> None: ...

class RegisterServiceAccepted(_message.Message):
    __slots__ = ("instanceGuid", "serviceGuid", "sessionGuid", "status", "registerTimeMillis", "expireTimeMillis")
    INSTANCEGUID_FIELD_NUMBER: _ClassVar[int]
    SERVICEGUID_FIELD_NUMBER: _ClassVar[int]
    SESSIONGUID_FIELD_NUMBER: _ClassVar[int]
    STATUS_FIELD_NUMBER: _ClassVar[int]
    REGISTERTIMEMILLIS_FIELD_NUMBER: _ClassVar[int]
    EXPIRETIMEMILLIS_FIELD_NUMBER: _ClassVar[int]
    instanceGuid: str
    serviceGuid: str
    sessionGuid: str
    status: str
    registerTimeMillis: int
    expireTimeMillis: int
    def __init__(self, instanceGuid: _Optional[str] = ..., serviceGuid: _Optional[str] = ..., sessionGuid: _Optional[str] = ..., status: _Optional[str] = ..., registerTimeMillis: _Optional[int] = ..., expireTimeMillis: _Optional[int] = ...) -> None: ...

class Heartbeat(_message.Message):
    __slots__ = ("instanceGuid", "status", "clientTimeMillis", "message")
    INSTANCEGUID_FIELD_NUMBER: _ClassVar[int]
    STATUS_FIELD_NUMBER: _ClassVar[int]
    CLIENTTIMEMILLIS_FIELD_NUMBER: _ClassVar[int]
    MESSAGE_FIELD_NUMBER: _ClassVar[int]
    instanceGuid: str
    status: str
    clientTimeMillis: int
    message: str
    def __init__(self, instanceGuid: _Optional[str] = ..., status: _Optional[str] = ..., clientTimeMillis: _Optional[int] = ..., message: _Optional[str] = ...) -> None: ...

class DeregisterCommand(_message.Message):
    __slots__ = ("instanceGuid", "reason")
    INSTANCEGUID_FIELD_NUMBER: _ClassVar[int]
    REASON_FIELD_NUMBER: _ClassVar[int]
    instanceGuid: str
    reason: str
    def __init__(self, instanceGuid: _Optional[str] = ..., reason: _Optional[str] = ...) -> None: ...

class Deregistered(_message.Message):
    __slots__ = ("instanceGuid", "status", "reason")
    INSTANCEGUID_FIELD_NUMBER: _ClassVar[int]
    STATUS_FIELD_NUMBER: _ClassVar[int]
    REASON_FIELD_NUMBER: _ClassVar[int]
    instanceGuid: str
    status: str
    reason: str
    def __init__(self, instanceGuid: _Optional[str] = ..., status: _Optional[str] = ..., reason: _Optional[str] = ...) -> None: ...

class ShutdownServiceCommand(_message.Message):
    __slots__ = ("instanceGuid", "reason")
    INSTANCEGUID_FIELD_NUMBER: _ClassVar[int]
    REASON_FIELD_NUMBER: _ClassVar[int]
    instanceGuid: str
    reason: str
    def __init__(self, instanceGuid: _Optional[str] = ..., reason: _Optional[str] = ...) -> None: ...

class ShutdownServiceAccepted(_message.Message):
    __slots__ = ("instanceGuid", "reason")
    INSTANCEGUID_FIELD_NUMBER: _ClassVar[int]
    REASON_FIELD_NUMBER: _ClassVar[int]
    instanceGuid: str
    reason: str
    def __init__(self, instanceGuid: _Optional[str] = ..., reason: _Optional[str] = ...) -> None: ...

class ErrorFrame(_message.Message):
    __slots__ = ("code", "message", "detail")
    CODE_FIELD_NUMBER: _ClassVar[int]
    MESSAGE_FIELD_NUMBER: _ClassVar[int]
    DETAIL_FIELD_NUMBER: _ClassVar[int]
    code: str
    message: str
    detail: str
    def __init__(self, code: _Optional[str] = ..., message: _Optional[str] = ..., detail: _Optional[str] = ...) -> None: ...
