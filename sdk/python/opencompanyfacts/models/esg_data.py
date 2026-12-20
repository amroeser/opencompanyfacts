from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from typing import cast

if TYPE_CHECKING:
  from ..models.esg_item import EsgItem





T = TypeVar("T", bound="EsgData")



@_attrs_define
class EsgData:
    """ 
        Attributes:
            fiscal_year (int):
            years (list[int]):
            items (list['EsgItem']):
            note (str):
     """

    fiscal_year: int
    years: list[int]
    items: list['EsgItem']
    note: str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        from ..models.esg_item import EsgItem
        fiscal_year = self.fiscal_year

        years = self.years



        items = []
        for items_item_data in self.items:
            items_item = items_item_data.to_dict()
            items.append(items_item)



        note = self.note


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "fiscal_year": fiscal_year,
            "years": years,
            "items": items,
            "note": note,
        })

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.esg_item import EsgItem
        d = dict(src_dict)
        fiscal_year = d.pop("fiscal_year")

        years = cast(list[int], d.pop("years"))


        items = []
        _items = d.pop("items")
        for items_item_data in (_items):
            items_item = EsgItem.from_dict(items_item_data)



            items.append(items_item)


        note = d.pop("note")

        esg_data = cls(
            fiscal_year=fiscal_year,
            years=years,
            items=items,
            note=note,
        )


        esg_data.additional_properties = d
        return esg_data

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
