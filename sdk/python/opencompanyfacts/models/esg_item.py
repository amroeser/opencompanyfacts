from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from ..types import UNSET, Unset
from typing import cast, Union
from typing import Union






T = TypeVar("T", bound="EsgItem")



@_attrs_define
class EsgItem:
    """ 
        Attributes:
            code (str):
            label (str):
            value (float):
            unit (str):
            source_filing_id (str):
            concept (Union[None, str]):
            method (str):
            confidence (float):
            page (Union[None, Unset, int]):
            char_offset (Union[None, Unset, int]):
            evidence (Union[None, Unset, str]):
            reported_value (Union[None, Unset, str]):
            reported_unit (Union[None, Unset, str]):
     """

    code: str
    label: str
    value: float
    unit: str
    source_filing_id: str
    concept: Union[None, str]
    method: str
    confidence: float
    page: Union[None, Unset, int] = UNSET
    char_offset: Union[None, Unset, int] = UNSET
    evidence: Union[None, Unset, str] = UNSET
    reported_value: Union[None, Unset, str] = UNSET
    reported_unit: Union[None, Unset, str] = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        code = self.code

        label = self.label

        value = self.value

        unit = self.unit

        source_filing_id = self.source_filing_id

        concept: Union[None, str]
        concept = self.concept

        method = self.method

        confidence = self.confidence

        page: Union[None, Unset, int]
        if isinstance(self.page, Unset):
            page = UNSET
        else:
            page = self.page

        char_offset: Union[None, Unset, int]
        if isinstance(self.char_offset, Unset):
            char_offset = UNSET
        else:
            char_offset = self.char_offset

        evidence: Union[None, Unset, str]
        if isinstance(self.evidence, Unset):
            evidence = UNSET
        else:
            evidence = self.evidence

        reported_value: Union[None, Unset, str]
        if isinstance(self.reported_value, Unset):
            reported_value = UNSET
        else:
            reported_value = self.reported_value

        reported_unit: Union[None, Unset, str]
        if isinstance(self.reported_unit, Unset):
            reported_unit = UNSET
        else:
            reported_unit = self.reported_unit


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "code": code,
            "label": label,
            "value": value,
            "unit": unit,
            "source_filing_id": source_filing_id,
            "concept": concept,
            "method": method,
            "confidence": confidence,
        })
        if page is not UNSET:
            field_dict["page"] = page
        if char_offset is not UNSET:
            field_dict["char_offset"] = char_offset
        if evidence is not UNSET:
            field_dict["evidence"] = evidence
        if reported_value is not UNSET:
            field_dict["reported_value"] = reported_value
        if reported_unit is not UNSET:
            field_dict["reported_unit"] = reported_unit

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        code = d.pop("code")

        label = d.pop("label")

        value = d.pop("value")

        unit = d.pop("unit")

        source_filing_id = d.pop("source_filing_id")

        def _parse_concept(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        concept = _parse_concept(d.pop("concept"))


        method = d.pop("method")

        confidence = d.pop("confidence")

        def _parse_page(data: object) -> Union[None, Unset, int]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, int], data)

        page = _parse_page(d.pop("page", UNSET))


        def _parse_char_offset(data: object) -> Union[None, Unset, int]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, int], data)

        char_offset = _parse_char_offset(d.pop("char_offset", UNSET))


        def _parse_evidence(data: object) -> Union[None, Unset, str]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, str], data)

        evidence = _parse_evidence(d.pop("evidence", UNSET))


        def _parse_reported_value(data: object) -> Union[None, Unset, str]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, str], data)

        reported_value = _parse_reported_value(d.pop("reported_value", UNSET))


        def _parse_reported_unit(data: object) -> Union[None, Unset, str]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, str], data)

        reported_unit = _parse_reported_unit(d.pop("reported_unit", UNSET))


        esg_item = cls(
            code=code,
            label=label,
            value=value,
            unit=unit,
            source_filing_id=source_filing_id,
            concept=concept,
            method=method,
            confidence=confidence,
            page=page,
            char_offset=char_offset,
            evidence=evidence,
            reported_value=reported_value,
            reported_unit=reported_unit,
        )


        esg_item.additional_properties = d
        return esg_item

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
