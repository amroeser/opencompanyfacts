from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from typing import cast
from typing import cast, Union

if TYPE_CHECKING:
  from ..models.index_levels_bars_item import IndexLevelsBarsItem





T = TypeVar("T", bound="IndexLevels")



@_attrs_define
class IndexLevels:
    """ 
        Attributes:
            code (str):
            currency (Union[None, str]):
            provider (Union[None, str]):
            attribution (Union[None, str]):
            bars (list['IndexLevelsBarsItem']):
     """

    code: str
    currency: Union[None, str]
    provider: Union[None, str]
    attribution: Union[None, str]
    bars: list['IndexLevelsBarsItem']
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        from ..models.index_levels_bars_item import IndexLevelsBarsItem
        code = self.code

        currency: Union[None, str]
        currency = self.currency

        provider: Union[None, str]
        provider = self.provider

        attribution: Union[None, str]
        attribution = self.attribution

        bars = []
        for bars_item_data in self.bars:
            bars_item = bars_item_data.to_dict()
            bars.append(bars_item)




        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "code": code,
            "currency": currency,
            "provider": provider,
            "attribution": attribution,
            "bars": bars,
        })

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.index_levels_bars_item import IndexLevelsBarsItem
        d = dict(src_dict)
        code = d.pop("code")

        def _parse_currency(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        currency = _parse_currency(d.pop("currency"))


        def _parse_provider(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        provider = _parse_provider(d.pop("provider"))


        def _parse_attribution(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        attribution = _parse_attribution(d.pop("attribution"))


        bars = []
        _bars = d.pop("bars")
        for bars_item_data in (_bars):
            bars_item = IndexLevelsBarsItem.from_dict(bars_item_data)



            bars.append(bars_item)


        index_levels = cls(
            code=code,
            currency=currency,
            provider=provider,
            attribution=attribution,
            bars=bars,
        )


        index_levels.additional_properties = d
        return index_levels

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
