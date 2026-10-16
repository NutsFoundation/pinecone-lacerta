from google.protobuf.internal import containers as _containers
from google.protobuf import descriptor as _descriptor
from google.protobuf import message as _message
from collections.abc import Iterable as _Iterable, Mapping as _Mapping
from typing import ClassVar as _ClassVar, Optional as _Optional, Union as _Union

DESCRIPTOR: _descriptor.FileDescriptor

class FetchServicePageRequest(_message.Message):
    __slots__ = ("keyword", "namespaceGuid", "applicationGuid", "offset", "limit")
    KEYWORD_FIELD_NUMBER: _ClassVar[int]
    NAMESPACEGUID_FIELD_NUMBER: _ClassVar[int]
    APPLICATIONGUID_FIELD_NUMBER: _ClassVar[int]
    OFFSET_FIELD_NUMBER: _ClassVar[int]
    LIMIT_FIELD_NUMBER: _ClassVar[int]
    keyword: str
    namespaceGuid: str
    applicationGuid: str
    offset: int
    limit: int
    def __init__(self, keyword: _Optional[str] = ..., namespaceGuid: _Optional[str] = ..., applicationGuid: _Optional[str] = ..., offset: _Optional[int] = ..., limit: _Optional[int] = ...) -> None: ...

class FetchServiceInstancePageRequest(_message.Message):
    __slots__ = ("serviceGuid", "status", "clientId", "offset", "limit")
    SERVICEGUID_FIELD_NUMBER: _ClassVar[int]
    STATUS_FIELD_NUMBER: _ClassVar[int]
    CLIENTID_FIELD_NUMBER: _ClassVar[int]
    OFFSET_FIELD_NUMBER: _ClassVar[int]
    LIMIT_FIELD_NUMBER: _ClassVar[int]
    serviceGuid: str
    status: str
    clientId: str
    offset: int
    limit: int
    def __init__(self, serviceGuid: _Optional[str] = ..., status: _Optional[str] = ..., clientId: _Optional[str] = ..., offset: _Optional[int] = ..., limit: _Optional[int] = ...) -> None: ...

class QueryServiceRequest(_message.Message):
    __slots__ = ("serviceGuid", "path")
    SERVICEGUID_FIELD_NUMBER: _ClassVar[int]
    PATH_FIELD_NUMBER: _ClassVar[int]
    serviceGuid: str
    path: str
    def __init__(self, serviceGuid: _Optional[str] = ..., path: _Optional[str] = ...) -> None: ...

class QueryServiceInstanceRequest(_message.Message):
    __slots__ = ("instanceGuid", "clientId")
    INSTANCEGUID_FIELD_NUMBER: _ClassVar[int]
    CLIENTID_FIELD_NUMBER: _ClassVar[int]
    instanceGuid: str
    clientId: str
    def __init__(self, instanceGuid: _Optional[str] = ..., clientId: _Optional[str] = ...) -> None: ...

class FetchNamespaceChildrenRequest(_message.Message):
    __slots__ = ("parentGuid", "path")
    PARENTGUID_FIELD_NUMBER: _ClassVar[int]
    PATH_FIELD_NUMBER: _ClassVar[int]
    parentGuid: str
    path: str
    def __init__(self, parentGuid: _Optional[str] = ..., path: _Optional[str] = ...) -> None: ...

class FetchServiceInsMetaByClientIdRequest(_message.Message):
    __slots__ = ("clientId",)
    CLIENTID_FIELD_NUMBER: _ClassVar[int]
    clientId: int
    def __init__(self, clientId: _Optional[int] = ...) -> None: ...

class FetchServiceInsMetaByServiceIdRequest(_message.Message):
    __slots__ = ("serviceId",)
    SERVICEID_FIELD_NUMBER: _ClassVar[int]
    serviceId: str
    def __init__(self, serviceId: _Optional[str] = ...) -> None: ...

class QueryServiceMetaByPathRequest(_message.Message):
    __slots__ = ("path",)
    PATH_FIELD_NUMBER: _ClassVar[int]
    path: str
    def __init__(self, path: _Optional[str] = ...) -> None: ...

class QueryServiceMetaByGuidRequest(_message.Message):
    __slots__ = ("guid",)
    GUID_FIELD_NUMBER: _ClassVar[int]
    guid: str
    def __init__(self, guid: _Optional[str] = ...) -> None: ...

class EvalCreationStatementRequest(_message.Message):
    __slots__ = ("jonsStatement",)
    JONSSTATEMENT_FIELD_NUMBER: _ClassVar[int]
    jonsStatement: str
    def __init__(self, jonsStatement: _Optional[str] = ...) -> None: ...

class CreateNewServiceRequest(_message.Message):
    __slots__ = ("parentAppPath", "meta")
    PARENTAPPPATH_FIELD_NUMBER: _ClassVar[int]
    META_FIELD_NUMBER: _ClassVar[int]
    parentAppPath: str
    meta: ServiceMetaDTO
    def __init__(self, parentAppPath: _Optional[str] = ..., meta: _Optional[_Union[ServiceMetaDTO, _Mapping]] = ...) -> None: ...

class ServiceDTO(_message.Message):
    __slots__ = ("guid", "name", "displayName", "description", "type", "fullName", "groupNamespace", "groupName", "scenario", "primaryImplLang", "extraInformation", "level")
    GUID_FIELD_NUMBER: _ClassVar[int]
    NAME_FIELD_NUMBER: _ClassVar[int]
    DISPLAYNAME_FIELD_NUMBER: _ClassVar[int]
    DESCRIPTION_FIELD_NUMBER: _ClassVar[int]
    TYPE_FIELD_NUMBER: _ClassVar[int]
    FULLNAME_FIELD_NUMBER: _ClassVar[int]
    GROUPNAMESPACE_FIELD_NUMBER: _ClassVar[int]
    GROUPNAME_FIELD_NUMBER: _ClassVar[int]
    SCENARIO_FIELD_NUMBER: _ClassVar[int]
    PRIMARYIMPLLANG_FIELD_NUMBER: _ClassVar[int]
    EXTRAINFORMATION_FIELD_NUMBER: _ClassVar[int]
    LEVEL_FIELD_NUMBER: _ClassVar[int]
    guid: str
    name: str
    displayName: str
    description: str
    type: str
    fullName: str
    groupNamespace: str
    groupName: str
    scenario: str
    primaryImplLang: str
    extraInformation: str
    level: str
    def __init__(self, guid: _Optional[str] = ..., name: _Optional[str] = ..., displayName: _Optional[str] = ..., description: _Optional[str] = ..., type: _Optional[str] = ..., fullName: _Optional[str] = ..., groupNamespace: _Optional[str] = ..., groupName: _Optional[str] = ..., scenario: _Optional[str] = ..., primaryImplLang: _Optional[str] = ..., extraInformation: _Optional[str] = ..., level: _Optional[str] = ...) -> None: ...

class ServiceMetaDTO(_message.Message):
    __slots__ = ("guid", "name", "type", "alias", "resourceType", "serviceType", "displayName", "description", "fullName", "groupNamespace", "groupName", "scenario", "primaryImplLang", "extraInformation", "level")
    GUID_FIELD_NUMBER: _ClassVar[int]
    NAME_FIELD_NUMBER: _ClassVar[int]
    TYPE_FIELD_NUMBER: _ClassVar[int]
    ALIAS_FIELD_NUMBER: _ClassVar[int]
    RESOURCETYPE_FIELD_NUMBER: _ClassVar[int]
    SERVICETYPE_FIELD_NUMBER: _ClassVar[int]
    DISPLAYNAME_FIELD_NUMBER: _ClassVar[int]
    DESCRIPTION_FIELD_NUMBER: _ClassVar[int]
    FULLNAME_FIELD_NUMBER: _ClassVar[int]
    GROUPNAMESPACE_FIELD_NUMBER: _ClassVar[int]
    GROUPNAME_FIELD_NUMBER: _ClassVar[int]
    SCENARIO_FIELD_NUMBER: _ClassVar[int]
    PRIMARYIMPLLANG_FIELD_NUMBER: _ClassVar[int]
    EXTRAINFORMATION_FIELD_NUMBER: _ClassVar[int]
    LEVEL_FIELD_NUMBER: _ClassVar[int]
    guid: str
    name: str
    type: str
    alias: str
    resourceType: str
    serviceType: str
    displayName: str
    description: str
    fullName: str
    groupNamespace: str
    groupName: str
    scenario: str
    primaryImplLang: str
    extraInformation: str
    level: str
    def __init__(self, guid: _Optional[str] = ..., name: _Optional[str] = ..., type: _Optional[str] = ..., alias: _Optional[str] = ..., resourceType: _Optional[str] = ..., serviceType: _Optional[str] = ..., displayName: _Optional[str] = ..., description: _Optional[str] = ..., fullName: _Optional[str] = ..., groupNamespace: _Optional[str] = ..., groupName: _Optional[str] = ..., scenario: _Optional[str] = ..., primaryImplLang: _Optional[str] = ..., extraInformation: _Optional[str] = ..., level: _Optional[str] = ...) -> None: ...

class ServiceInstanceDTO(_message.Message):
    __slots__ = ("guid", "serviceGuid", "deployGuid", "connectionId", "clientId", "transportType", "remoteAddress", "endpointProtocol", "endpointHost", "endpointPort", "endpointPath", "endpointAddress", "status", "statusReason", "version", "zone", "weight", "metadataJson")
    GUID_FIELD_NUMBER: _ClassVar[int]
    SERVICEGUID_FIELD_NUMBER: _ClassVar[int]
    DEPLOYGUID_FIELD_NUMBER: _ClassVar[int]
    CONNECTIONID_FIELD_NUMBER: _ClassVar[int]
    CLIENTID_FIELD_NUMBER: _ClassVar[int]
    TRANSPORTTYPE_FIELD_NUMBER: _ClassVar[int]
    REMOTEADDRESS_FIELD_NUMBER: _ClassVar[int]
    ENDPOINTPROTOCOL_FIELD_NUMBER: _ClassVar[int]
    ENDPOINTHOST_FIELD_NUMBER: _ClassVar[int]
    ENDPOINTPORT_FIELD_NUMBER: _ClassVar[int]
    ENDPOINTPATH_FIELD_NUMBER: _ClassVar[int]
    ENDPOINTADDRESS_FIELD_NUMBER: _ClassVar[int]
    STATUS_FIELD_NUMBER: _ClassVar[int]
    STATUSREASON_FIELD_NUMBER: _ClassVar[int]
    VERSION_FIELD_NUMBER: _ClassVar[int]
    ZONE_FIELD_NUMBER: _ClassVar[int]
    WEIGHT_FIELD_NUMBER: _ClassVar[int]
    METADATAJSON_FIELD_NUMBER: _ClassVar[int]
    guid: str
    serviceGuid: str
    deployGuid: str
    connectionId: str
    clientId: str
    transportType: str
    remoteAddress: str
    endpointProtocol: str
    endpointHost: str
    endpointPort: int
    endpointPath: str
    endpointAddress: str
    status: str
    statusReason: str
    version: str
    zone: str
    weight: int
    metadataJson: str
    def __init__(self, guid: _Optional[str] = ..., serviceGuid: _Optional[str] = ..., deployGuid: _Optional[str] = ..., connectionId: _Optional[str] = ..., clientId: _Optional[str] = ..., transportType: _Optional[str] = ..., remoteAddress: _Optional[str] = ..., endpointProtocol: _Optional[str] = ..., endpointHost: _Optional[str] = ..., endpointPort: _Optional[int] = ..., endpointPath: _Optional[str] = ..., endpointAddress: _Optional[str] = ..., status: _Optional[str] = ..., statusReason: _Optional[str] = ..., version: _Optional[str] = ..., zone: _Optional[str] = ..., weight: _Optional[int] = ..., metadataJson: _Optional[str] = ...) -> None: ...

class NamespaceNodeDTO(_message.Message):
    __slots__ = ("guid", "name", "type", "description", "leaf")
    GUID_FIELD_NUMBER: _ClassVar[int]
    NAME_FIELD_NUMBER: _ClassVar[int]
    TYPE_FIELD_NUMBER: _ClassVar[int]
    DESCRIPTION_FIELD_NUMBER: _ClassVar[int]
    LEAF_FIELD_NUMBER: _ClassVar[int]
    guid: str
    name: str
    type: str
    description: str
    leaf: bool
    def __init__(self, guid: _Optional[str] = ..., name: _Optional[str] = ..., type: _Optional[str] = ..., description: _Optional[str] = ..., leaf: bool = ...) -> None: ...

class ServicePageReply(_message.Message):
    __slots__ = ("items", "total", "offset", "limit")
    ITEMS_FIELD_NUMBER: _ClassVar[int]
    TOTAL_FIELD_NUMBER: _ClassVar[int]
    OFFSET_FIELD_NUMBER: _ClassVar[int]
    LIMIT_FIELD_NUMBER: _ClassVar[int]
    items: _containers.RepeatedCompositeFieldContainer[ServiceDTO]
    total: int
    offset: int
    limit: int
    def __init__(self, items: _Optional[_Iterable[_Union[ServiceDTO, _Mapping]]] = ..., total: _Optional[int] = ..., offset: _Optional[int] = ..., limit: _Optional[int] = ...) -> None: ...

class ServiceInstancePageReply(_message.Message):
    __slots__ = ("items", "total", "offset", "limit")
    ITEMS_FIELD_NUMBER: _ClassVar[int]
    TOTAL_FIELD_NUMBER: _ClassVar[int]
    OFFSET_FIELD_NUMBER: _ClassVar[int]
    LIMIT_FIELD_NUMBER: _ClassVar[int]
    items: _containers.RepeatedCompositeFieldContainer[ServiceInstanceDTO]
    total: int
    offset: int
    limit: int
    def __init__(self, items: _Optional[_Iterable[_Union[ServiceInstanceDTO, _Mapping]]] = ..., total: _Optional[int] = ..., offset: _Optional[int] = ..., limit: _Optional[int] = ...) -> None: ...

class ServiceReply(_message.Message):
    __slots__ = ("service",)
    SERVICE_FIELD_NUMBER: _ClassVar[int]
    service: ServiceDTO
    def __init__(self, service: _Optional[_Union[ServiceDTO, _Mapping]] = ...) -> None: ...

class ServiceInstanceReply(_message.Message):
    __slots__ = ("instance",)
    INSTANCE_FIELD_NUMBER: _ClassVar[int]
    instance: ServiceInstanceDTO
    def __init__(self, instance: _Optional[_Union[ServiceInstanceDTO, _Mapping]] = ...) -> None: ...

class NamespaceChildrenReply(_message.Message):
    __slots__ = ("items",)
    ITEMS_FIELD_NUMBER: _ClassVar[int]
    items: _containers.RepeatedCompositeFieldContainer[NamespaceNodeDTO]
    def __init__(self, items: _Optional[_Iterable[_Union[NamespaceNodeDTO, _Mapping]]] = ...) -> None: ...

class ServiceMetaListReply(_message.Message):
    __slots__ = ("items",)
    ITEMS_FIELD_NUMBER: _ClassVar[int]
    items: _containers.RepeatedCompositeFieldContainer[ServiceMetaDTO]
    def __init__(self, items: _Optional[_Iterable[_Union[ServiceMetaDTO, _Mapping]]] = ...) -> None: ...

class ServiceMetaReply(_message.Message):
    __slots__ = ("meta",)
    META_FIELD_NUMBER: _ClassVar[int]
    meta: ServiceMetaDTO
    def __init__(self, meta: _Optional[_Union[ServiceMetaDTO, _Mapping]] = ...) -> None: ...

class GuidReply(_message.Message):
    __slots__ = ("guid",)
    GUID_FIELD_NUMBER: _ClassVar[int]
    guid: str
    def __init__(self, guid: _Optional[str] = ...) -> None: ...
