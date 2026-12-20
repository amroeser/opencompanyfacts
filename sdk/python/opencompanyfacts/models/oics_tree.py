from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from ..types import UNSET, Unset
from typing import cast
from typing import Union

if TYPE_CHECKING:
  from ..models.oics_node import OicsNode





T = TypeVar("T", bound="OicsTree")



@_attrs_define
class OicsTree:
    """ 
        Attributes:
            version (str):
            attribution (str):
            classified_companies (int):
            sectors (list['OicsNode']):
            licence_url (Union[Unset, str]):  Default: 'https://creativecommons.org/licenses/by/4.0/'.
     """

    version: str
    attribution: str
    classified_companies: int
    sectors: list['OicsNode']
    licence_url: Union[Unset, str] = 'https://creativecommons.org/licenses/by/4.0/'
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        from ..models.oics_node import OicsNode
        version = self.version

        attribution = self.attribution

        classified_companies = self.classified_companies

        sectors = []
        for sectors_item_data in self.sectors:
            sectors_item = sectors_item_data.to_dict()
            sectors.append(sectors_item)



        licence_url = self.licence_url


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "version": version,
            "attribution": attribution,
            "classified_companies": classified_companies,
            "sectors": sectors,
        })
        if licence_url is not UNSET:
            field_dict["licence_url"] = licence_url

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.oics_node import OicsNode
        d = dict(src_dict)
        version = d.pop("version")

        attribution = d.pop("attribution")

        classified_companies = d.pop("classified_companies")

        sectors = []
        _sectors = d.pop("sectors")
        for sectors_item_data in (_sectors):
            sectors_item = OicsNode.from_dict(sectors_item_data)



            sectors.append(sectors_item)


        licence_url = d.pop("licence_url", UNSET)

        oics_tree = cls(
            version=version,
            attribution=attribution,
            classified_companies=classified_companies,
            sectors=sectors,
            licence_url=licence_url,
        )


        oics_tree.additional_properties = d
        return oics_tree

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
