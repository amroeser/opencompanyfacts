from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset







T = TypeVar("T", bound="RatiosV1CompaniesKeyRatiosGetResponseRatiosV1CompaniesKeyRatiosGet")



@_attrs_define
class RatiosV1CompaniesKeyRatiosGetResponseRatiosV1CompaniesKeyRatiosGet:
    """ 
     """

    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        
        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        ratios_v1_companies_key_ratios_get_response_ratios_v1_companies_key_ratios_get = cls(
        )


        ratios_v1_companies_key_ratios_get_response_ratios_v1_companies_key_ratios_get.additional_properties = d
        return ratios_v1_companies_key_ratios_get_response_ratios_v1_companies_key_ratios_get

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
