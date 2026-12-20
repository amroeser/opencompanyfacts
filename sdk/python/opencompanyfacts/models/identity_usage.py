from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from typing import cast, Union






T = TypeVar("T", bound="IdentityUsage")



@_attrs_define
class IdentityUsage:
    """ 
        Attributes:
            identity (str):
            prefix (Union[None, str]):
            name (Union[None, str]):
            requests (int):
            errors (int):
            avg_ms (float):
     """

    identity: str
    prefix: Union[None, str]
    name: Union[None, str]
    requests: int
    errors: int
    avg_ms: float
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        identity = self.identity

        prefix: Union[None, str]
        prefix = self.prefix

        name: Union[None, str]
        name = self.name

        requests = self.requests

        errors = self.errors

        avg_ms = self.avg_ms


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "identity": identity,
            "prefix": prefix,
            "name": name,
            "requests": requests,
            "errors": errors,
            "avg_ms": avg_ms,
        })

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        identity = d.pop("identity")

        def _parse_prefix(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        prefix = _parse_prefix(d.pop("prefix"))


        def _parse_name(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        name = _parse_name(d.pop("name"))


        requests = d.pop("requests")

        errors = d.pop("errors")

        avg_ms = d.pop("avg_ms")

        identity_usage = cls(
            identity=identity,
            prefix=prefix,
            name=name,
            requests=requests,
            errors=errors,
            avg_ms=avg_ms,
        )


        identity_usage.additional_properties = d
        return identity_usage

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
