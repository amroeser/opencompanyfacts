from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset







T = TypeVar("T", bound="UsageRow")



@_attrs_define
class UsageRow:
    """ 
        Attributes:
            day (str):
            method (str):
            route (str):
            requests (int):
            errors (int):
            avg_ms (float):
     """

    day: str
    method: str
    route: str
    requests: int
    errors: int
    avg_ms: float
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        day = self.day

        method = self.method

        route = self.route

        requests = self.requests

        errors = self.errors

        avg_ms = self.avg_ms


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "day": day,
            "method": method,
            "route": route,
            "requests": requests,
            "errors": errors,
            "avg_ms": avg_ms,
        })

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        day = d.pop("day")

        method = d.pop("method")

        route = d.pop("route")

        requests = d.pop("requests")

        errors = d.pop("errors")

        avg_ms = d.pop("avg_ms")

        usage_row = cls(
            day=day,
            method=method,
            route=route,
            requests=requests,
            errors=errors,
            avg_ms=avg_ms,
        )


        usage_row.additional_properties = d
        return usage_row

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
