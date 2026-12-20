from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from ..types import UNSET, Unset
from typing import cast, Union
from typing import Union






T = TypeVar("T", bound="Level")



@_attrs_define
class Level:
    """ 
        Attributes:
            date (str):
            close (float):
            change_1d_pct (Union[None, Unset, float]):
            change_ytd_pct (Union[None, Unset, float]):
            change_1y_pct (Union[None, Unset, float]):
     """

    date: str
    close: float
    change_1d_pct: Union[None, Unset, float] = UNSET
    change_ytd_pct: Union[None, Unset, float] = UNSET
    change_1y_pct: Union[None, Unset, float] = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        date = self.date

        close = self.close

        change_1d_pct: Union[None, Unset, float]
        if isinstance(self.change_1d_pct, Unset):
            change_1d_pct = UNSET
        else:
            change_1d_pct = self.change_1d_pct

        change_ytd_pct: Union[None, Unset, float]
        if isinstance(self.change_ytd_pct, Unset):
            change_ytd_pct = UNSET
        else:
            change_ytd_pct = self.change_ytd_pct

        change_1y_pct: Union[None, Unset, float]
        if isinstance(self.change_1y_pct, Unset):
            change_1y_pct = UNSET
        else:
            change_1y_pct = self.change_1y_pct


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "date": date,
            "close": close,
        })
        if change_1d_pct is not UNSET:
            field_dict["change_1d_pct"] = change_1d_pct
        if change_ytd_pct is not UNSET:
            field_dict["change_ytd_pct"] = change_ytd_pct
        if change_1y_pct is not UNSET:
            field_dict["change_1y_pct"] = change_1y_pct

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        date = d.pop("date")

        close = d.pop("close")

        def _parse_change_1d_pct(data: object) -> Union[None, Unset, float]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, float], data)

        change_1d_pct = _parse_change_1d_pct(d.pop("change_1d_pct", UNSET))


        def _parse_change_ytd_pct(data: object) -> Union[None, Unset, float]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, float], data)

        change_ytd_pct = _parse_change_ytd_pct(d.pop("change_ytd_pct", UNSET))


        def _parse_change_1y_pct(data: object) -> Union[None, Unset, float]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, float], data)

        change_1y_pct = _parse_change_1y_pct(d.pop("change_1y_pct", UNSET))


        level = cls(
            date=date,
            close=close,
            change_1d_pct=change_1d_pct,
            change_ytd_pct=change_ytd_pct,
            change_1y_pct=change_1y_pct,
        )


        level.additional_properties = d
        return level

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
