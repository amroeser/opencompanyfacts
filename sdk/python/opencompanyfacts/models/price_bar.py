from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from ..types import UNSET, Unset
from typing import cast, Union
from typing import Union






T = TypeVar("T", bound="PriceBar")



@_attrs_define
class PriceBar:
    """ 
        Attributes:
            date (str):
            close (float):
            open_ (Union[None, Unset, float]):
            high (Union[None, Unset, float]):
            low (Union[None, Unset, float]):
            adj_close (Union[None, Unset, float]):
            volume (Union[None, Unset, int]):
     """

    date: str
    close: float
    open_: Union[None, Unset, float] = UNSET
    high: Union[None, Unset, float] = UNSET
    low: Union[None, Unset, float] = UNSET
    adj_close: Union[None, Unset, float] = UNSET
    volume: Union[None, Unset, int] = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        date = self.date

        close = self.close

        open_: Union[None, Unset, float]
        if isinstance(self.open_, Unset):
            open_ = UNSET
        else:
            open_ = self.open_

        high: Union[None, Unset, float]
        if isinstance(self.high, Unset):
            high = UNSET
        else:
            high = self.high

        low: Union[None, Unset, float]
        if isinstance(self.low, Unset):
            low = UNSET
        else:
            low = self.low

        adj_close: Union[None, Unset, float]
        if isinstance(self.adj_close, Unset):
            adj_close = UNSET
        else:
            adj_close = self.adj_close

        volume: Union[None, Unset, int]
        if isinstance(self.volume, Unset):
            volume = UNSET
        else:
            volume = self.volume


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "date": date,
            "close": close,
        })
        if open_ is not UNSET:
            field_dict["open"] = open_
        if high is not UNSET:
            field_dict["high"] = high
        if low is not UNSET:
            field_dict["low"] = low
        if adj_close is not UNSET:
            field_dict["adj_close"] = adj_close
        if volume is not UNSET:
            field_dict["volume"] = volume

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        date = d.pop("date")

        close = d.pop("close")

        def _parse_open_(data: object) -> Union[None, Unset, float]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, float], data)

        open_ = _parse_open_(d.pop("open", UNSET))


        def _parse_high(data: object) -> Union[None, Unset, float]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, float], data)

        high = _parse_high(d.pop("high", UNSET))


        def _parse_low(data: object) -> Union[None, Unset, float]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, float], data)

        low = _parse_low(d.pop("low", UNSET))


        def _parse_adj_close(data: object) -> Union[None, Unset, float]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, float], data)

        adj_close = _parse_adj_close(d.pop("adj_close", UNSET))


        def _parse_volume(data: object) -> Union[None, Unset, int]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, int], data)

        volume = _parse_volume(d.pop("volume", UNSET))


        price_bar = cls(
            date=date,
            close=close,
            open_=open_,
            high=high,
            low=low,
            adj_close=adj_close,
            volume=volume,
        )


        price_bar.additional_properties = d
        return price_bar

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
