from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from typing import cast, Union






T = TypeVar("T", bound="ManagerRef")



@_attrs_define
class ManagerRef:
    """ 
        Attributes:
            cik (str):
            name (str):
            period_end (Union[None, str]):
            total_value_usd (Union[None, float]):
            positions (int):
     """

    cik: str
    name: str
    period_end: Union[None, str]
    total_value_usd: Union[None, float]
    positions: int
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        cik = self.cik

        name = self.name

        period_end: Union[None, str]
        period_end = self.period_end

        total_value_usd: Union[None, float]
        total_value_usd = self.total_value_usd

        positions = self.positions


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "cik": cik,
            "name": name,
            "period_end": period_end,
            "total_value_usd": total_value_usd,
            "positions": positions,
        })

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        cik = d.pop("cik")

        name = d.pop("name")

        def _parse_period_end(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        period_end = _parse_period_end(d.pop("period_end"))


        def _parse_total_value_usd(data: object) -> Union[None, float]:
            if data is None:
                return data
            return cast(Union[None, float], data)

        total_value_usd = _parse_total_value_usd(d.pop("total_value_usd"))


        positions = d.pop("positions")

        manager_ref = cls(
            cik=cik,
            name=name,
            period_end=period_end,
            total_value_usd=total_value_usd,
            positions=positions,
        )


        manager_ref.additional_properties = d
        return manager_ref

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
