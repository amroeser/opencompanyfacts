from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from typing import cast
from typing import cast, Union

if TYPE_CHECKING:
  from ..models.oics_node import OicsNode





T = TypeVar("T", bound="CompanyOics")



@_attrs_define
class CompanyOics:
    """ 
        Attributes:
            code (str):
            name (str):
            level (str):
            definition (Union[None, str]):
            path (list['OicsNode']):
            confidence (Union[None, float]):
            method (Union[None, str]):
            basis (Union[None, str]):
            version (Union[None, str]):
            attribution (str):
     """

    code: str
    name: str
    level: str
    definition: Union[None, str]
    path: list['OicsNode']
    confidence: Union[None, float]
    method: Union[None, str]
    basis: Union[None, str]
    version: Union[None, str]
    attribution: str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        from ..models.oics_node import OicsNode
        code = self.code

        name = self.name

        level = self.level

        definition: Union[None, str]
        definition = self.definition

        path = []
        for path_item_data in self.path:
            path_item = path_item_data.to_dict()
            path.append(path_item)



        confidence: Union[None, float]
        confidence = self.confidence

        method: Union[None, str]
        method = self.method

        basis: Union[None, str]
        basis = self.basis

        version: Union[None, str]
        version = self.version

        attribution = self.attribution


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "code": code,
            "name": name,
            "level": level,
            "definition": definition,
            "path": path,
            "confidence": confidence,
            "method": method,
            "basis": basis,
            "version": version,
            "attribution": attribution,
        })

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.oics_node import OicsNode
        d = dict(src_dict)
        code = d.pop("code")

        name = d.pop("name")

        level = d.pop("level")

        def _parse_definition(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        definition = _parse_definition(d.pop("definition"))


        path = []
        _path = d.pop("path")
        for path_item_data in (_path):
            path_item = OicsNode.from_dict(path_item_data)



            path.append(path_item)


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


        def _parse_basis(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        basis = _parse_basis(d.pop("basis"))


        def _parse_version(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        version = _parse_version(d.pop("version"))


        attribution = d.pop("attribution")

        company_oics = cls(
            code=code,
            name=name,
            level=level,
            definition=definition,
            path=path,
            confidence=confidence,
            method=method,
            basis=basis,
            version=version,
            attribution=attribution,
        )


        company_oics.additional_properties = d
        return company_oics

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
