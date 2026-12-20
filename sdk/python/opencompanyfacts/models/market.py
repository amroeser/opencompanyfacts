from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from typing import cast
from typing import cast, Union

if TYPE_CHECKING:
  from ..models.market_metric import MarketMetric





T = TypeVar("T", bound="Market")



@_attrs_define
class Market:
    """ 
        Attributes:
            company_id (str):
            symbol (Union[None, str]):
            currency (Union[None, str]):
            provider (Union[None, str]):
            attribution (Union[None, str]):
            last_close (Union[None, float]):
            last_date (Union[None, str]):
            change_pct_1d (Union[None, float]):
            low_52w (Union[None, float]):
            high_52w (Union[None, float]):
            fundamentals_year (Union[None, int]):
            fundamentals_currency (Union[None, str]):
            metrics (list['MarketMetric']):
            notes (list[str]):
     """

    company_id: str
    symbol: Union[None, str]
    currency: Union[None, str]
    provider: Union[None, str]
    attribution: Union[None, str]
    last_close: Union[None, float]
    last_date: Union[None, str]
    change_pct_1d: Union[None, float]
    low_52w: Union[None, float]
    high_52w: Union[None, float]
    fundamentals_year: Union[None, int]
    fundamentals_currency: Union[None, str]
    metrics: list['MarketMetric']
    notes: list[str]
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        from ..models.market_metric import MarketMetric
        company_id = self.company_id

        symbol: Union[None, str]
        symbol = self.symbol

        currency: Union[None, str]
        currency = self.currency

        provider: Union[None, str]
        provider = self.provider

        attribution: Union[None, str]
        attribution = self.attribution

        last_close: Union[None, float]
        last_close = self.last_close

        last_date: Union[None, str]
        last_date = self.last_date

        change_pct_1d: Union[None, float]
        change_pct_1d = self.change_pct_1d

        low_52w: Union[None, float]
        low_52w = self.low_52w

        high_52w: Union[None, float]
        high_52w = self.high_52w

        fundamentals_year: Union[None, int]
        fundamentals_year = self.fundamentals_year

        fundamentals_currency: Union[None, str]
        fundamentals_currency = self.fundamentals_currency

        metrics = []
        for metrics_item_data in self.metrics:
            metrics_item = metrics_item_data.to_dict()
            metrics.append(metrics_item)



        notes = self.notes




        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "company_id": company_id,
            "symbol": symbol,
            "currency": currency,
            "provider": provider,
            "attribution": attribution,
            "last_close": last_close,
            "last_date": last_date,
            "change_pct_1d": change_pct_1d,
            "low_52w": low_52w,
            "high_52w": high_52w,
            "fundamentals_year": fundamentals_year,
            "fundamentals_currency": fundamentals_currency,
            "metrics": metrics,
            "notes": notes,
        })

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.market_metric import MarketMetric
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


        def _parse_last_close(data: object) -> Union[None, float]:
            if data is None:
                return data
            return cast(Union[None, float], data)

        last_close = _parse_last_close(d.pop("last_close"))


        def _parse_last_date(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        last_date = _parse_last_date(d.pop("last_date"))


        def _parse_change_pct_1d(data: object) -> Union[None, float]:
            if data is None:
                return data
            return cast(Union[None, float], data)

        change_pct_1d = _parse_change_pct_1d(d.pop("change_pct_1d"))


        def _parse_low_52w(data: object) -> Union[None, float]:
            if data is None:
                return data
            return cast(Union[None, float], data)

        low_52w = _parse_low_52w(d.pop("low_52w"))


        def _parse_high_52w(data: object) -> Union[None, float]:
            if data is None:
                return data
            return cast(Union[None, float], data)

        high_52w = _parse_high_52w(d.pop("high_52w"))


        def _parse_fundamentals_year(data: object) -> Union[None, int]:
            if data is None:
                return data
            return cast(Union[None, int], data)

        fundamentals_year = _parse_fundamentals_year(d.pop("fundamentals_year"))


        def _parse_fundamentals_currency(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        fundamentals_currency = _parse_fundamentals_currency(d.pop("fundamentals_currency"))


        metrics = []
        _metrics = d.pop("metrics")
        for metrics_item_data in (_metrics):
            metrics_item = MarketMetric.from_dict(metrics_item_data)



            metrics.append(metrics_item)


        notes = cast(list[str], d.pop("notes"))


        market = cls(
            company_id=company_id,
            symbol=symbol,
            currency=currency,
            provider=provider,
            attribution=attribution,
            last_close=last_close,
            last_date=last_date,
            change_pct_1d=change_pct_1d,
            low_52w=low_52w,
            high_52w=high_52w,
            fundamentals_year=fundamentals_year,
            fundamentals_currency=fundamentals_currency,
            metrics=metrics,
            notes=notes,
        )


        market.additional_properties = d
        return market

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
