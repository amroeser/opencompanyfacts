from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from typing import cast

if TYPE_CHECKING:
  from ..models.facet import Facet





T = TypeVar("T", bound="CompanyFacets")



@_attrs_define
class CompanyFacets:
    """ 
        Attributes:
            countries (list['Facet']):
            industries (list['Facet']):
     """

    countries: list['Facet']
    industries: list['Facet']
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        from ..models.facet import Facet
        countries = []
        for countries_item_data in self.countries:
            countries_item = countries_item_data.to_dict()
            countries.append(countries_item)



        industries = []
        for industries_item_data in self.industries:
            industries_item = industries_item_data.to_dict()
            industries.append(industries_item)




        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "countries": countries,
            "industries": industries,
        })

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.facet import Facet
        d = dict(src_dict)
        countries = []
        _countries = d.pop("countries")
        for countries_item_data in (_countries):
            countries_item = Facet.from_dict(countries_item_data)



            countries.append(countries_item)


        industries = []
        _industries = d.pop("industries")
        for industries_item_data in (_industries):
            industries_item = Facet.from_dict(industries_item_data)



            industries.append(industries_item)


        company_facets = cls(
            countries=countries,
            industries=industries,
        )


        company_facets.additional_properties = d
        return company_facets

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
