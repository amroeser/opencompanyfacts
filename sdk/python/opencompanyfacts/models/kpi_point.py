from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from ..types import UNSET, Unset
from typing import cast, Union
from typing import Union






T = TypeVar("T", bound="KpiPoint")



@_attrs_define
class KpiPoint:
    """ 
        Attributes:
            fiscal_year (int):
            value (float):
            yoy (Union[None, float]):
            source_filing_id (Union[None, Unset, str]):
            page (Union[None, Unset, int]):
     """

    fiscal_year: int
    value: float
    yoy: Union[None, float]
    source_filing_id: Union[None, Unset, str] = UNSET
    page: Union[None, Unset, int] = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        fiscal_year = self.fiscal_year

        value = self.value

        yoy: Union[None, float]
        yoy = self.yoy

        source_filing_id: Union[None, Unset, str]
        if isinstance(self.source_filing_id, Unset):
            source_filing_id = UNSET
        else:
            source_filing_id = self.source_filing_id

        page: Union[None, Unset, int]
        if isinstance(self.page, Unset):
            page = UNSET
        else:
            page = self.page


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "fiscal_year": fiscal_year,
            "value": value,
            "yoy": yoy,
        })
        if source_filing_id is not UNSET:
            field_dict["source_filing_id"] = source_filing_id
        if page is not UNSET:
            field_dict["page"] = page

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        fiscal_year = d.pop("fiscal_year")

        value = d.pop("value")

        def _parse_yoy(data: object) -> Union[None, float]:
            if data is None:
                return data
            return cast(Union[None, float], data)

        yoy = _parse_yoy(d.pop("yoy"))


        def _parse_source_filing_id(data: object) -> Union[None, Unset, str]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, str], data)

        source_filing_id = _parse_source_filing_id(d.pop("source_filing_id", UNSET))


        def _parse_page(data: object) -> Union[None, Unset, int]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, int], data)

        page = _parse_page(d.pop("page", UNSET))


        kpi_point = cls(
            fiscal_year=fiscal_year,
            value=value,
            yoy=yoy,
            source_filing_id=source_filing_id,
            page=page,
        )


        kpi_point.additional_properties = d
        return kpi_point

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
