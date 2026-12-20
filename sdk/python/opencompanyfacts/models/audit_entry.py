from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from typing import cast
from typing import cast, Union

if TYPE_CHECKING:
  from ..models.audit_entry_detail import AuditEntryDetail





T = TypeVar("T", bound="AuditEntry")



@_attrs_define
class AuditEntry:
    """ 
        Attributes:
            at (str):
            actor (str):
            action (str):
            target (Union[None, str]):
            detail (AuditEntryDetail):
            request_id (Union[None, str]):
     """

    at: str
    actor: str
    action: str
    target: Union[None, str]
    detail: 'AuditEntryDetail'
    request_id: Union[None, str]
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        from ..models.audit_entry_detail import AuditEntryDetail
        at = self.at

        actor = self.actor

        action = self.action

        target: Union[None, str]
        target = self.target

        detail = self.detail.to_dict()

        request_id: Union[None, str]
        request_id = self.request_id


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "at": at,
            "actor": actor,
            "action": action,
            "target": target,
            "detail": detail,
            "request_id": request_id,
        })

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.audit_entry_detail import AuditEntryDetail
        d = dict(src_dict)
        at = d.pop("at")

        actor = d.pop("actor")

        action = d.pop("action")

        def _parse_target(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        target = _parse_target(d.pop("target"))


        detail = AuditEntryDetail.from_dict(d.pop("detail"))




        def _parse_request_id(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        request_id = _parse_request_id(d.pop("request_id"))


        audit_entry = cls(
            at=at,
            actor=actor,
            action=action,
            target=target,
            detail=detail,
            request_id=request_id,
        )


        audit_entry.additional_properties = d
        return audit_entry

    @property
    def additional_keys(self) -> list[str]:
        return list(self.additional_properties.keys())

    def __getitem__(self, key: str) -> Any:
        return self.additional_properties[key]

    def __setitem__(self, key: str, value: Any) -> None:
        self.additional_properties[key] = value

    def __delitem__(self, key: str) -> None:
        del self.additional_properties[key]

    def __contains__(self, key: str) -> bool:
        return key in self.additional_properties
