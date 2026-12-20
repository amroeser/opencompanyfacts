from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from typing import cast
from typing import cast, Union

if TYPE_CHECKING:
  from ..models.concept_mapping import ConceptMapping





T = TypeVar("T", bound="LineItem")



@_attrs_define
class LineItem:
    """ 
        Attributes:
            code (str):
            name (str):
            statement (str):
            parent_code (Union[None, str]):
            depth (int):
            sort_order (int):
            template (str):
            description (str):
            mappings (list['ConceptMapping']):
     """

    code: str
    name: str
    statement: str
    parent_code: Union[None, str]
    depth: int
    sort_order: int
    template: str
    description: str
    mappings: list['ConceptMapping']
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        from ..models.concept_mapping import ConceptMapping
        code = self.code

        name = self.name

        statement = self.statement

        parent_code: Union[None, str]
        parent_code = self.parent_code

        depth = self.depth

        sort_order = self.sort_order

        template = self.template

        description = self.description

        mappings = []
        for mappings_item_data in self.mappings:
            mappings_item = mappings_item_data.to_dict()
            mappings.append(mappings_item)




        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "code": code,
            "name": name,
            "statement": statement,
            "parent_code": parent_code,
            "depth": depth,
            "sort_order": sort_order,
            "template": template,
            "description": description,
            "mappings": mappings,
        })

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.concept_mapping import ConceptMapping
        d = dict(src_dict)
        code = d.pop("code")

        name = d.pop("name")

        statement = d.pop("statement")

        def _parse_parent_code(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        parent_code = _parse_parent_code(d.pop("parent_code"))


        depth = d.pop("depth")

        sort_order = d.pop("sort_order")

        template = d.pop("template")

        description = d.pop("description")

        mappings = []
        _mappings = d.pop("mappings")
        for mappings_item_data in (_mappings):
            mappings_item = ConceptMapping.from_dict(mappings_item_data)



            mappings.append(mappings_item)


        line_item = cls(
            code=code,
            name=name,
            statement=statement,
            parent_code=parent_code,
            depth=depth,
            sort_order=sort_order,
            template=template,
            description=description,
            mappings=mappings,
        )


        line_item.additional_properties = d
        return line_item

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
