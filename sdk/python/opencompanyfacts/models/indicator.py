from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from typing import cast






T = TypeVar("T", bound="Indicator")



@_attrs_define
class Indicator:
    """ 
        Attributes:
            code (str):
            label (str):
            unit (str):
            category (str):
            description (str):
            source_priority (list[str]):
            countries (list[str]):
     """

    code: str
    label: str
    unit: str
    category: str
    description: str
    source_priority: list[str]
    countries: list[str]
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        code = self.code

        label = self.label

        unit = self.unit

        category = self.category

        description = self.description

        source_priority = self.source_priority



        countries = self.countries




        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "code": code,
            "label": label,
            "unit": unit,
            "category": category,
            "description": description,
            "source_priority": source_priority,
            "countries": countries,
        })

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        code = d.pop("code")

        label = d.pop("label")

        unit = d.pop("unit")

        category = d.pop("category")

        description = d.pop("description")

        source_priority = cast(list[str], d.pop("source_priority"))


        countries = cast(list[str], d.pop("countries"))


        indicator = cls(
            code=code,
            label=label,
            unit=unit,
            category=category,
            description=description,
            source_priority=source_priority,
            countries=countries,
        )


        indicator.additional_properties = d
        return indicator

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
