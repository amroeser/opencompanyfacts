from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from ..types import UNSET, Unset
from typing import cast, Union
from typing import Union






T = TypeVar("T", bound="KpiCell")



@_attrs_define
class KpiCell:
    """ 
        Attributes:
            value (float):
            unit (str):
            reported_value (str):
            reported_unit (Union[None, str]):
            row_label (str):
            page (Union[None, int]):
            filing_id (str):
            table_id (str):
            confidence (float):
            check_source (bool):
            alternatives (int):
            xbrl_check (Union[None, Unset, str]):
     """

    value: float
    unit: str
    reported_value: str
    reported_unit: Union[None, str]
    row_label: str
    page: Union[None, int]
    filing_id: str
    table_id: str
    confidence: float
    check_source: bool
    alternatives: int
    xbrl_check: Union[None, Unset, str] = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        value = self.value

        unit = self.unit

        reported_value = self.reported_value

        reported_unit: Union[None, str]
        reported_unit = self.reported_unit

        row_label = self.row_label

        page: Union[None, int]
        page = self.page

        filing_id = self.filing_id

        table_id = self.table_id

        confidence = self.confidence

        check_source = self.check_source

        alternatives = self.alternatives

        xbrl_check: Union[None, Unset, str]
        if isinstance(self.xbrl_check, Unset):
            xbrl_check = UNSET
        else:
            xbrl_check = self.xbrl_check


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "value": value,
            "unit": unit,
            "reported_value": reported_value,
            "reported_unit": reported_unit,
            "row_label": row_label,
            "page": page,
            "filing_id": filing_id,
            "table_id": table_id,
            "confidence": confidence,
            "check_source": check_source,
            "alternatives": alternatives,
        })
        if xbrl_check is not UNSET:
            field_dict["xbrl_check"] = xbrl_check

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        value = d.pop("value")

        unit = d.pop("unit")

        reported_value = d.pop("reported_value")

        def _parse_reported_unit(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        reported_unit = _parse_reported_unit(d.pop("reported_unit"))


        row_label = d.pop("row_label")

        def _parse_page(data: object) -> Union[None, int]:
            if data is None:
                return data
            return cast(Union[None, int], data)

        page = _parse_page(d.pop("page"))


        filing_id = d.pop("filing_id")

        table_id = d.pop("table_id")

        confidence = d.pop("confidence")

        check_source = d.pop("check_source")

        alternatives = d.pop("alternatives")

        def _parse_xbrl_check(data: object) -> Union[None, Unset, str]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, str], data)

        xbrl_check = _parse_xbrl_check(d.pop("xbrl_check", UNSET))


        kpi_cell = cls(
            value=value,
            unit=unit,
            reported_value=reported_value,
            reported_unit=reported_unit,
            row_label=row_label,
            page=page,
            filing_id=filing_id,
            table_id=table_id,
            confidence=confidence,
            check_source=check_source,
            alternatives=alternatives,
            xbrl_check=xbrl_check,
        )


        kpi_cell.additional_properties = d
        return kpi_cell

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
