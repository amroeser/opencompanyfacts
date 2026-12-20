from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from typing import cast
from typing import cast, Union

if TYPE_CHECKING:
  from ..models.holder import Holder
  from ..models.holders_source import HoldersSource
  from ..models.holders_match_methods import HoldersMatchMethods





T = TypeVar("T", bound="Holders")



@_attrs_define
class Holders:
    """ 
        Attributes:
            period_end (Union[None, str]):
            holders_total (Union[None, int]):
            value_total_usd (Union[None, float]):
            items (list['Holder']):
            match_methods (HoldersMatchMethods):
            source (HoldersSource):
            note (str):
     """

    period_end: Union[None, str]
    holders_total: Union[None, int]
    value_total_usd: Union[None, float]
    items: list['Holder']
    match_methods: 'HoldersMatchMethods'
    source: 'HoldersSource'
    note: str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        from ..models.holder import Holder
        from ..models.holders_source import HoldersSource
        from ..models.holders_match_methods import HoldersMatchMethods
        period_end: Union[None, str]
        period_end = self.period_end

        holders_total: Union[None, int]
        holders_total = self.holders_total

        value_total_usd: Union[None, float]
        value_total_usd = self.value_total_usd

        items = []
        for items_item_data in self.items:
            items_item = items_item_data.to_dict()
            items.append(items_item)



        match_methods = self.match_methods.to_dict()

        source = self.source.to_dict()

        note = self.note


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "period_end": period_end,
            "holders_total": holders_total,
            "value_total_usd": value_total_usd,
            "items": items,
            "match_methods": match_methods,
            "source": source,
            "note": note,
        })

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.holder import Holder
        from ..models.holders_source import HoldersSource
        from ..models.holders_match_methods import HoldersMatchMethods
        d = dict(src_dict)
        def _parse_period_end(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        period_end = _parse_period_end(d.pop("period_end"))


        def _parse_holders_total(data: object) -> Union[None, int]:
            if data is None:
                return data
            return cast(Union[None, int], data)

        holders_total = _parse_holders_total(d.pop("holders_total"))


        def _parse_value_total_usd(data: object) -> Union[None, float]:
            if data is None:
                return data
            return cast(Union[None, float], data)

        value_total_usd = _parse_value_total_usd(d.pop("value_total_usd"))


        items = []
        _items = d.pop("items")
        for items_item_data in (_items):
            items_item = Holder.from_dict(items_item_data)



            items.append(items_item)


        match_methods = HoldersMatchMethods.from_dict(d.pop("match_methods"))




        source = HoldersSource.from_dict(d.pop("source"))




        note = d.pop("note")

        holders = cls(
            period_end=period_end,
            holders_total=holders_total,
            value_total_usd=value_total_usd,
            items=items,
            match_methods=match_methods,
            source=source,
            note=note,
        )


        holders.additional_properties = d
        return holders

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
