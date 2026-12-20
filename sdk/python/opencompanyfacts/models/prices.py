from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from ..types import UNSET, Unset
from typing import cast
from typing import cast, Union
from typing import Union

if TYPE_CHECKING:
  from ..models.prices_market_cap_item import PricesMarketCapItem
  from ..models.price_bar import PriceBar





T = TypeVar("T", bound="Prices")



@_attrs_define
class Prices:
    """ 
        Attributes:
            company_id (str):
            symbol (Union[None, str]):
            currency (Union[None, str]):
            provider (Union[None, str]):
            attribution (Union[None, str]):
            interval (str):
            bars (list['PriceBar']):
            market_cap (Union[Unset, list['PricesMarketCapItem']]):
     """

    company_id: str
    symbol: Union[None, str]
    currency: Union[None, str]
    provider: Union[None, str]
    attribution: Union[None, str]
    interval: str
    bars: list['PriceBar']
    market_cap: Union[Unset, list['PricesMarketCapItem']] = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        from ..models.prices_market_cap_item import PricesMarketCapItem
        from ..models.price_bar import PriceBar
        company_id = self.company_id

        symbol: Union[None, str]
        symbol = self.symbol

        currency: Union[None, str]
        currency = self.currency

        provider: Union[None, str]
        provider = self.provider

        attribution: Union[None, str]
        attribution = self.attribution

        interval = self.interval

        bars = []
        for bars_item_data in self.bars:
            bars_item = bars_item_data.to_dict()
            bars.append(bars_item)



        market_cap: Union[Unset, list[dict[str, Any]]] = UNSET
        if not isinstance(self.market_cap, Unset):
            market_cap = []
            for market_cap_item_data in self.market_cap:
                market_cap_item = market_cap_item_data.to_dict()
                market_cap.append(market_cap_item)




        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "company_id": company_id,
            "symbol": symbol,
            "currency": currency,
            "provider": provider,
            "attribution": attribution,
            "interval": interval,
            "bars": bars,
        })
        if market_cap is not UNSET:
            field_dict["market_cap"] = market_cap

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.prices_market_cap_item import PricesMarketCapItem
        from ..models.price_bar import PriceBar
        d = dict(src_dict)
        company_id = d.pop("company_id")

        def _parse_symbol(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        symbol = _parse_symbol(d.pop("symbol"))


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


        interval = d.pop("interval")

        bars = []
        _bars = d.pop("bars")
        for bars_item_data in (_bars):
            bars_item = PriceBar.from_dict(bars_item_data)



            bars.append(bars_item)


        market_cap = []
        _market_cap = d.pop("market_cap", UNSET)
        for market_cap_item_data in (_market_cap or []):
            market_cap_item = PricesMarketCapItem.from_dict(market_cap_item_data)



            market_cap.append(market_cap_item)


        prices = cls(
            company_id=company_id,
            symbol=symbol,
            currency=currency,
            provider=provider,
            attribution=attribution,
            interval=interval,
            bars=bars,
            market_cap=market_cap,
        )


        prices.additional_properties = d
        return prices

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
