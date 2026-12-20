from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from typing import cast

if TYPE_CHECKING:
  from ..models.insider_tx import InsiderTx
  from ..models.insiders_source import InsidersSource





T = TypeVar("T", bound="Insiders")



@_attrs_define
class Insiders:
    """ 
        Attributes:
            items (list['InsiderTx']):
            total (int):
            source (InsidersSource):
            note (str):
     """

    items: list['InsiderTx']
    total: int
    source: 'InsidersSource'
    note: str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        from ..models.insider_tx import InsiderTx
        from ..models.insiders_source import InsidersSource
        items = []
        for items_item_data in self.items:
            items_item = items_item_data.to_dict()
            items.append(items_item)



        total = self.total

        source = self.source.to_dict()

        note = self.note


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "items": items,
            "total": total,
            "source": source,
            "note": note,
        })

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.insider_tx import InsiderTx
        from ..models.insiders_source import InsidersSource
        d = dict(src_dict)
        items = []
        _items = d.pop("items")
        for items_item_data in (_items):
            items_item = InsiderTx.from_dict(items_item_data)



            items.append(items_item)


        total = d.pop("total")

        source = InsidersSource.from_dict(d.pop("source"))




        note = d.pop("note")

        insiders = cls(
            items=items,
            total=total,
            source=source,
            note=note,
        )


        insiders.additional_properties = d
        return insiders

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
