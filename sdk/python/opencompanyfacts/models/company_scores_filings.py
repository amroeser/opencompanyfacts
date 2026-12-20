from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from typing import cast

if TYPE_CHECKING:
  from ..models.company_scores_filings_additional_property import CompanyScoresFilingsAdditionalProperty





T = TypeVar("T", bound="CompanyScoresFilings")



@_attrs_define
class CompanyScoresFilings:
    """ 
     """

    additional_properties: dict[str, 'CompanyScoresFilingsAdditionalProperty'] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        from ..models.company_scores_filings_additional_property import CompanyScoresFilingsAdditionalProperty
        
        field_dict: dict[str, Any] = {}
        for prop_name, prop in self.additional_properties.items():
            field_dict[prop_name] = prop.to_dict()

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.company_scores_filings_additional_property import CompanyScoresFilingsAdditionalProperty
        d = dict(src_dict)
        company_scores_filings = cls(
        )


        additional_properties = {}
        for prop_name, prop_dict in d.items():
            additional_property = CompanyScoresFilingsAdditionalProperty.from_dict(prop_dict)



            additional_properties[prop_name] = additional_property

        company_scores_filings.additional_properties = additional_properties
        return company_scores_filings

    @property
    def additional_keys(self) -> list[str]:
        return list(self.additional_properties.keys())

    def __getitem__(self, key: str) -> 'CompanyScoresFilingsAdditionalProperty':
        return self.additional_properties[key]

    def __setitem__(self, key: str, value: 'CompanyScoresFilingsAdditionalProperty') -> None:
        self.additional_properties[key] = value

    def __delitem__(self, key: str) -> None:
        del self.additional_properties[key]

    def __contains__(self, key: str) -> bool:
        return key in self.additional_properties
