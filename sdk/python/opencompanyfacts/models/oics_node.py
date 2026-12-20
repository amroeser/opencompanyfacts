from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from ..types import UNSET, Unset
from typing import cast
from typing import cast, Union
from typing import Union






T = TypeVar("T", bound="OicsNode")



@_attrs_define
class OicsNode:
    """ 
        Attributes:
            code (str):
            level (str):
            name (str):
            class_id (Union[None, Unset, str]):
            definition (Union[None, Unset, str]):
            aliases (Union[Unset, list[str]]):
            companies (Union[Unset, int]):  Default: 0.
            children (Union[Unset, list['OicsNode']]):
     """

    code: str
    level: str
    name: str
    class_id: Union[None, Unset, str] = UNSET
    definition: Union[None, Unset, str] = UNSET
    aliases: Union[Unset, list[str]] = UNSET
    companies: Union[Unset, int] = 0
    children: Union[Unset, list['OicsNode']] = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        code = self.code

        level = self.level

        name = self.name

        class_id: Union[None, Unset, str]
        if isinstance(self.class_id, Unset):
            class_id = UNSET
        else:
            class_id = self.class_id

        definition: Union[None, Unset, str]
        if isinstance(self.definition, Unset):
            definition = UNSET
        else:
            definition = self.definition

        aliases: Union[Unset, list[str]] = UNSET
        if not isinstance(self.aliases, Unset):
            aliases = self.aliases



        companies = self.companies

        children: Union[Unset, list[dict[str, Any]]] = UNSET
        if not isinstance(self.children, Unset):
            children = []
            for children_item_data in self.children:
                children_item = children_item_data.to_dict()
                children.append(children_item)




        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "code": code,
            "level": level,
            "name": name,
        })
        if class_id is not UNSET:
            field_dict["class_id"] = class_id
        if definition is not UNSET:
            field_dict["definition"] = definition
        if aliases is not UNSET:
            field_dict["aliases"] = aliases
        if companies is not UNSET:
            field_dict["companies"] = companies
        if children is not UNSET:
            field_dict["children"] = children

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        code = d.pop("code")

        level = d.pop("level")

        name = d.pop("name")

        def _parse_class_id(data: object) -> Union[None, Unset, str]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, str], data)

        class_id = _parse_class_id(d.pop("class_id", UNSET))


        def _parse_definition(data: object) -> Union[None, Unset, str]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, str], data)

        definition = _parse_definition(d.pop("definition", UNSET))


        aliases = cast(list[str], d.pop("aliases", UNSET))


        companies = d.pop("companies", UNSET)

        children = []
        _children = d.pop("children", UNSET)
        for children_item_data in (_children or []):
            children_item = OicsNode.from_dict(children_item_data)



            children.append(children_item)


        oics_node = cls(
            code=code,
            level=level,
            name=name,
            class_id=class_id,
            definition=definition,
            aliases=aliases,
            companies=companies,
            children=children,
        )


        oics_node.additional_properties = d
        return oics_node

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
