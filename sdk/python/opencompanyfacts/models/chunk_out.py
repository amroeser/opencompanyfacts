from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from typing import cast
from typing import cast, Union






T = TypeVar("T", bound="ChunkOut")



@_attrs_define
class ChunkOut:
    """ 
        Attributes:
            id (str):
            filing_id (str):
            ordinal (int):
            char_start (int):
            char_end (int):
            page_from (Union[None, int]):
            page_to (Union[None, int]):
            section_path (list[str]):
            content (str):
     """

    id: str
    filing_id: str
    ordinal: int
    char_start: int
    char_end: int
    page_from: Union[None, int]
    page_to: Union[None, int]
    section_path: list[str]
    content: str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        id = self.id

        filing_id = self.filing_id

        ordinal = self.ordinal

        char_start = self.char_start

        char_end = self.char_end

        page_from: Union[None, int]
        page_from = self.page_from

        page_to: Union[None, int]
        page_to = self.page_to

        section_path = self.section_path



        content = self.content


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "id": id,
            "filing_id": filing_id,
            "ordinal": ordinal,
            "char_start": char_start,
            "char_end": char_end,
            "page_from": page_from,
            "page_to": page_to,
            "section_path": section_path,
            "content": content,
        })

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        id = d.pop("id")

        filing_id = d.pop("filing_id")

        ordinal = d.pop("ordinal")

        char_start = d.pop("char_start")

        char_end = d.pop("char_end")

        def _parse_page_from(data: object) -> Union[None, int]:
            if data is None:
                return data
            return cast(Union[None, int], data)

        page_from = _parse_page_from(d.pop("page_from"))


        def _parse_page_to(data: object) -> Union[None, int]:
            if data is None:
                return data
            return cast(Union[None, int], data)

        page_to = _parse_page_to(d.pop("page_to"))


        section_path = cast(list[str], d.pop("section_path"))


        content = d.pop("content")

        chunk_out = cls(
            id=id,
            filing_id=filing_id,
            ordinal=ordinal,
            char_start=char_start,
            char_end=char_end,
            page_from=page_from,
            page_to=page_to,
            section_path=section_path,
            content=content,
        )


        chunk_out.additional_properties = d
        return chunk_out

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
