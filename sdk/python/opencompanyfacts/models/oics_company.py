from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from typing import cast, Union






T = TypeVar("T", bound="OicsCompany")



@_attrs_define
class OicsCompany:
    """ 
        Attributes:
            id (str):
            slug (str):
            name (str):
            country_code (Union[None, str]):
            oics_code (str):
            oics_name (str):
            confidence (Union[None, float]):
            method (Union[None, str]):
     """

    id: str
    slug: str
    name: str
    country_code: Union[None, str]
    oics_code: str
    oics_name: str
    confidence: Union[None, float]
    method: Union[None, str]
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        id = self.id

        slug = self.slug

        name = self.name

        country_code: Union[None, str]
        country_code = self.country_code

        oics_code = self.oics_code

        oics_name = self.oics_name

        confidence: Union[None, float]
        confidence = self.confidence

        method: Union[None, str]
        method = self.method


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "id": id,
            "slug": slug,
            "name": name,
            "country_code": country_code,
            "oics_code": oics_code,
            "oics_name": oics_name,
            "confidence": confidence,
            "method": method,
        })

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        id = d.pop("id")

        slug = d.pop("slug")

        name = d.pop("name")

        def _parse_country_code(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        country_code = _parse_country_code(d.pop("country_code"))


        oics_code = d.pop("oics_code")

        oics_name = d.pop("oics_name")

        def _parse_confidence(data: object) -> Union[None, float]:
            if data is None:
                return data
            return cast(Union[None, float], data)

        confidence = _parse_confidence(d.pop("confidence"))


        def _parse_method(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        method = _parse_method(d.pop("method"))


        oics_company = cls(
            id=id,
            slug=slug,
            name=name,
            country_code=country_code,
            oics_code=oics_code,
            oics_name=oics_name,
            confidence=confidence,
            method=method,
        )


        oics_company.additional_properties = d
        return oics_company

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
