from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from ..types import UNSET, Unset
from typing import cast, Union
from typing import Union






T = TypeVar("T", bound="Cagr")



@_attrs_define
class Cagr:
    """ 
        Attributes:
            years (int):
            value (Union[None, float]):
            from_year (Union[None, int]):
            to_year (Union[None, int]):
            null_reason (Union[None, Unset, str]):
     """

    years: int
    value: Union[None, float]
    from_year: Union[None, int]
    to_year: Union[None, int]
    null_reason: Union[None, Unset, str] = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        years = self.years

        value: Union[None, float]
        value = self.value

        from_year: Union[None, int]
        from_year = self.from_year

        to_year: Union[None, int]
        to_year = self.to_year

        null_reason: Union[None, Unset, str]
        if isinstance(self.null_reason, Unset):
            null_reason = UNSET
        else:
            null_reason = self.null_reason


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "years": years,
            "value": value,
            "from_year": from_year,
            "to_year": to_year,
        })
        if null_reason is not UNSET:
            field_dict["null_reason"] = null_reason

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        years = d.pop("years")

        def _parse_value(data: object) -> Union[None, float]:
            if data is None:
                return data
            return cast(Union[None, float], data)

        value = _parse_value(d.pop("value"))


        def _parse_from_year(data: object) -> Union[None, int]:
            if data is None:
                return data
            return cast(Union[None, int], data)

        from_year = _parse_from_year(d.pop("from_year"))


        def _parse_to_year(data: object) -> Union[None, int]:
            if data is None:
                return data
            return cast(Union[None, int], data)

        to_year = _parse_to_year(d.pop("to_year"))


        def _parse_null_reason(data: object) -> Union[None, Unset, str]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, str], data)

        null_reason = _parse_null_reason(d.pop("null_reason", UNSET))


        cagr = cls(
            years=years,
            value=value,
            from_year=from_year,
            to_year=to_year,
            null_reason=null_reason,
        )


        cagr.additional_properties = d
        return cagr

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
