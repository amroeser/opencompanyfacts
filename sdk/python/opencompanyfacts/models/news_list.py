from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from typing import cast

if TYPE_CHECKING:
  from ..models.news_item import NewsItem





T = TypeVar("T", bound="NewsList")



@_attrs_define
class NewsList:
    """ 
        Attributes:
            total (int):
            attribution (str):
            items (list['NewsItem']):
     """

    total: int
    attribution: str
    items: list['NewsItem']
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        from ..models.news_item import NewsItem
        total = self.total

        attribution = self.attribution

        items = []
        for items_item_data in self.items:
            items_item = items_item_data.to_dict()
            items.append(items_item)




        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "total": total,
            "attribution": attribution,
            "items": items,
        })

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.news_item import NewsItem
        d = dict(src_dict)
        total = d.pop("total")

        attribution = d.pop("attribution")

        items = []
        _items = d.pop("items")
        for items_item_data in (_items):
            items_item = NewsItem.from_dict(items_item_data)



            items.append(items_item)


        news_list = cls(
            total=total,
            attribution=attribution,
            items=items,
        )


        news_list.additional_properties = d
        return news_list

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
