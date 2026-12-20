from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset







T = TypeVar("T", bound="FilingType")



@_attrs_define
class FilingType:
    """ 
        Attributes:
            code (str):
            name (str):
            description (str):
            category_key (str):
            category_name (str):
     """

    code: str
    name: str
    description: str
    category_key: str
    category_name: str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        code = self.code

        name = self.name

        description = self.description

        category_key = self.category_key

        category_name = self.category_name


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "code": code,
            "name": name,
            "description": description,
            "category_key": category_key,
            "category_name": category_name,
        })

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        code = d.pop("code")

        name = d.pop("name")

        description = d.pop("description")

        category_key = d.pop("category_key")

        category_name = d.pop("category_name")

        filing_type = cls(
            code=code,
            name=name,
            description=description,
            category_key=category_key,
            category_name=category_name,
        )


        filing_type.additional_properties = d
        return filing_type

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
