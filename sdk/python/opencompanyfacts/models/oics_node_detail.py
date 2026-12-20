from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from typing import cast

if TYPE_CHECKING:
  from ..models.oics_node import OicsNode
  from ..models.oics_company import OicsCompany





T = TypeVar("T", bound="OicsNodeDetail")



@_attrs_define
class OicsNodeDetail:
    """ 
        Attributes:
            node (OicsNode):
            path (list['OicsNode']):
            total (int):
            companies (list['OicsCompany']):
            attribution (str):
     """

    node: 'OicsNode'
    path: list['OicsNode']
    total: int
    companies: list['OicsCompany']
    attribution: str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        from ..models.oics_node import OicsNode
        from ..models.oics_company import OicsCompany
        node = self.node.to_dict()

        path = []
        for path_item_data in self.path:
            path_item = path_item_data.to_dict()
            path.append(path_item)



        total = self.total

        companies = []
        for companies_item_data in self.companies:
            companies_item = companies_item_data.to_dict()
            companies.append(companies_item)



        attribution = self.attribution


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "node": node,
            "path": path,
            "total": total,
            "companies": companies,
            "attribution": attribution,
        })

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.oics_node import OicsNode
        from ..models.oics_company import OicsCompany
        d = dict(src_dict)
        node = OicsNode.from_dict(d.pop("node"))




        path = []
        _path = d.pop("path")
        for path_item_data in (_path):
            path_item = OicsNode.from_dict(path_item_data)



            path.append(path_item)


        total = d.pop("total")

        companies = []
        _companies = d.pop("companies")
        for companies_item_data in (_companies):
            companies_item = OicsCompany.from_dict(companies_item_data)



            companies.append(companies_item)


        attribution = d.pop("attribution")

        oics_node_detail = cls(
            node=node,
            path=path,
            total=total,
            companies=companies,
            attribution=attribution,
        )


        oics_node_detail.additional_properties = d
        return oics_node_detail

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
