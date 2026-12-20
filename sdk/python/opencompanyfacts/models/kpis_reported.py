from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from typing import cast

if TYPE_CHECKING:
  from ..models.kpi_row import KpiRow





T = TypeVar("T", bound="KpisReported")



@_attrs_define
class KpisReported:
    """ 
        Attributes:
            catalog_version (str):
            years (list[int]):
            items (list['KpiRow']):
     """

    catalog_version: str
    years: list[int]
    items: list['KpiRow']
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        from ..models.kpi_row import KpiRow
        catalog_version = self.catalog_version

        years = self.years



        items = []
        for items_item_data in self.items:
            items_item = items_item_data.to_dict()
            items.append(items_item)




        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "catalog_version": catalog_version,
            "years": years,
            "items": items,
        })

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.kpi_row import KpiRow
        d = dict(src_dict)
        catalog_version = d.pop("catalog_version")

        years = cast(list[int], d.pop("years"))


        items = []
        _items = d.pop("items")
        for items_item_data in (_items):
            items_item = KpiRow.from_dict(items_item_data)



            items.append(items_item)


        kpis_reported = cls(
            catalog_version=catalog_version,
            years=years,
            items=items,
        )


        kpis_reported.additional_properties = d
        return kpis_reported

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
