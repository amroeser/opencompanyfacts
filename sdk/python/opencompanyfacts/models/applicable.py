from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from typing import cast






T = TypeVar("T", bound="Applicable")



@_attrs_define
class Applicable:
    """ 
        Attributes:
            topic (str):
            name (str):
            jurisdictions (list[str]):
            reasons (list[str]):
     """

    topic: str
    name: str
    jurisdictions: list[str]
    reasons: list[str]
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        topic = self.topic

        name = self.name

        jurisdictions = self.jurisdictions



        reasons = self.reasons




        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "topic": topic,
            "name": name,
            "jurisdictions": jurisdictions,
            "reasons": reasons,
        })

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        topic = d.pop("topic")

        name = d.pop("name")

        jurisdictions = cast(list[str], d.pop("jurisdictions"))


        reasons = cast(list[str], d.pop("reasons"))


        applicable = cls(
            topic=topic,
            name=name,
            jurisdictions=jurisdictions,
            reasons=reasons,
        )


        applicable.additional_properties = d
        return applicable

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
