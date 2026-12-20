from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from ..types import UNSET, Unset
from typing import cast, Union
from typing import Union






T = TypeVar("T", bound="KeyFigure")



@_attrs_define
class KeyFigure:
    """ 
        Attributes:
            code (str):
            label (str):
            value (float):
            source_filing_id (str):
            concept (Union[None, str]):
            method (Union[None, Unset, str]):
            page (Union[None, Unset, int]):
     """

    code: str
    label: str
    value: float
    source_filing_id: str
    concept: Union[None, str]
    method: Union[None, Unset, str] = UNSET
    page: Union[None, Unset, int] = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        code = self.code

        label = self.label

        value = self.value

        source_filing_id = self.source_filing_id

        concept: Union[None, str]
        concept = self.concept

        method: Union[None, Unset, str]
        if isinstance(self.method, Unset):
            method = UNSET
        else:
            method = self.method

        page: Union[None, Unset, int]
        if isinstance(self.page, Unset):
            page = UNSET
        else:
            page = self.page


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "code": code,
            "label": label,
            "value": value,
            "source_filing_id": source_filing_id,
            "concept": concept,
        })
        if method is not UNSET:
            field_dict["method"] = method
        if page is not UNSET:
            field_dict["page"] = page

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        code = d.pop("code")

        label = d.pop("label")

        value = d.pop("value")

        source_filing_id = d.pop("source_filing_id")

        def _parse_concept(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        concept = _parse_concept(d.pop("concept"))


        def _parse_method(data: object) -> Union[None, Unset, str]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, str], data)

        method = _parse_method(d.pop("method", UNSET))


        def _parse_page(data: object) -> Union[None, Unset, int]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, int], data)

        page = _parse_page(d.pop("page", UNSET))


        key_figure = cls(
            code=code,
            label=label,
            value=value,
            source_filing_id=source_filing_id,
            concept=concept,
            method=method,
            page=page,
        )


        key_figure.additional_properties = d
        return key_figure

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
