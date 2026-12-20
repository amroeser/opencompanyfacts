from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from typing import cast

if TYPE_CHECKING:
  from ..models.company_regulation_profile import CompanyRegulationProfile
  from ..models.reg_item import RegItem
  from ..models.applicable import Applicable





T = TypeVar("T", bound="CompanyRegulation")



@_attrs_define
class CompanyRegulation:
    """ 
        Attributes:
            company_id (str):
            profile (CompanyRegulationProfile):
            applicable (list['Applicable']):
            items (list['RegItem']):
            note (str):
     """

    company_id: str
    profile: 'CompanyRegulationProfile'
    applicable: list['Applicable']
    items: list['RegItem']
    note: str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        from ..models.company_regulation_profile import CompanyRegulationProfile
        from ..models.reg_item import RegItem
        from ..models.applicable import Applicable
        company_id = self.company_id

        profile = self.profile.to_dict()

        applicable = []
        for applicable_item_data in self.applicable:
            applicable_item = applicable_item_data.to_dict()
            applicable.append(applicable_item)



        items = []
        for items_item_data in self.items:
            items_item = items_item_data.to_dict()
            items.append(items_item)



        note = self.note


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "company_id": company_id,
            "profile": profile,
            "applicable": applicable,
            "items": items,
            "note": note,
        })

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.company_regulation_profile import CompanyRegulationProfile
        from ..models.reg_item import RegItem
        from ..models.applicable import Applicable
        d = dict(src_dict)
        company_id = d.pop("company_id")

        profile = CompanyRegulationProfile.from_dict(d.pop("profile"))




        applicable = []
        _applicable = d.pop("applicable")
        for applicable_item_data in (_applicable):
            applicable_item = Applicable.from_dict(applicable_item_data)



            applicable.append(applicable_item)


        items = []
        _items = d.pop("items")
        for items_item_data in (_items):
            items_item = RegItem.from_dict(items_item_data)



            items.append(items_item)


        note = d.pop("note")

        company_regulation = cls(
            company_id=company_id,
            profile=profile,
            applicable=applicable,
            items=items,
            note=note,
        )


        company_regulation.additional_properties = d
        return company_regulation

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
