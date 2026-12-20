from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from typing import cast
from typing import cast, Union






T = TypeVar("T", bound="BatchPassage")



@_attrs_define
class BatchPassage:
    """ 
        Attributes:
            chunk_id (str):
            char_start (int):
            page_from (Union[None, int]):
            page_to (Union[None, int]):
            section_path (list[str]):
            snippet (str):
            score (float):
     """

    chunk_id: str
    char_start: int
    page_from: Union[None, int]
    page_to: Union[None, int]
    section_path: list[str]
    snippet: str
    score: float
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        chunk_id = self.chunk_id

        char_start = self.char_start

        page_from: Union[None, int]
        page_from = self.page_from

        page_to: Union[None, int]
        page_to = self.page_to

        section_path = self.section_path



        snippet = self.snippet

        score = self.score


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "chunk_id": chunk_id,
            "char_start": char_start,
            "page_from": page_from,
            "page_to": page_to,
            "section_path": section_path,
            "snippet": snippet,
            "score": score,
        })

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        chunk_id = d.pop("chunk_id")

        char_start = d.pop("char_start")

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


        snippet = d.pop("snippet")

        score = d.pop("score")

        batch_passage = cls(
            chunk_id=chunk_id,
            char_start=char_start,
            page_from=page_from,
            page_to=page_to,
            section_path=section_path,
            snippet=snippet,
            score=score,
        )


        batch_passage.additional_properties = d
        return batch_passage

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
