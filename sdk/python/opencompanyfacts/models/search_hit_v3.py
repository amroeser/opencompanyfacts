from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from ..types import UNSET, Unset
from typing import cast
from typing import cast, Union
from typing import Union






T = TypeVar("T", bound="SearchHitV3")



@_attrs_define
class SearchHitV3:
    """ Backwards compatible: every v2 field stays; v3 adds score, mode and filing metadata.

        Attributes:
            chunk_id (str):
            filing_id (str):
            filing_title (str):
            company_name (str):
            company_slug (str):
            section_path (list[str]):
            char_start (int):
            snippet (str):
            rank (float):
            page_from (Union[None, Unset, int]):
            page_to (Union[None, Unset, int]):
            score (Union[Unset, float]):  Default: 0.0.
            mode (Union[Unset, str]):  Default: 'text'.
            filing_type (Union[None, Unset, str]):
            released_at (Union[None, Unset, str]):
            fiscal_year (Union[None, Unset, int]):
            text_rank (Union[None, Unset, int]):
            vector_rank (Union[None, Unset, int]):
     """

    chunk_id: str
    filing_id: str
    filing_title: str
    company_name: str
    company_slug: str
    section_path: list[str]
    char_start: int
    snippet: str
    rank: float
    page_from: Union[None, Unset, int] = UNSET
    page_to: Union[None, Unset, int] = UNSET
    score: Union[Unset, float] = 0.0
    mode: Union[Unset, str] = 'text'
    filing_type: Union[None, Unset, str] = UNSET
    released_at: Union[None, Unset, str] = UNSET
    fiscal_year: Union[None, Unset, int] = UNSET
    text_rank: Union[None, Unset, int] = UNSET
    vector_rank: Union[None, Unset, int] = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        chunk_id = self.chunk_id

        filing_id = self.filing_id

        filing_title = self.filing_title

        company_name = self.company_name

        company_slug = self.company_slug

        section_path = self.section_path



        char_start = self.char_start

        snippet = self.snippet

        rank = self.rank

        page_from: Union[None, Unset, int]
        if isinstance(self.page_from, Unset):
            page_from = UNSET
        else:
            page_from = self.page_from

        page_to: Union[None, Unset, int]
        if isinstance(self.page_to, Unset):
            page_to = UNSET
        else:
            page_to = self.page_to

        score = self.score

        mode = self.mode

        filing_type: Union[None, Unset, str]
        if isinstance(self.filing_type, Unset):
            filing_type = UNSET
        else:
            filing_type = self.filing_type

        released_at: Union[None, Unset, str]
        if isinstance(self.released_at, Unset):
            released_at = UNSET
        else:
            released_at = self.released_at

        fiscal_year: Union[None, Unset, int]
        if isinstance(self.fiscal_year, Unset):
            fiscal_year = UNSET
        else:
            fiscal_year = self.fiscal_year

        text_rank: Union[None, Unset, int]
        if isinstance(self.text_rank, Unset):
            text_rank = UNSET
        else:
            text_rank = self.text_rank

        vector_rank: Union[None, Unset, int]
        if isinstance(self.vector_rank, Unset):
            vector_rank = UNSET
        else:
            vector_rank = self.vector_rank


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "chunk_id": chunk_id,
            "filing_id": filing_id,
            "filing_title": filing_title,
            "company_name": company_name,
            "company_slug": company_slug,
            "section_path": section_path,
            "char_start": char_start,
            "snippet": snippet,
            "rank": rank,
        })
        if page_from is not UNSET:
            field_dict["page_from"] = page_from
        if page_to is not UNSET:
            field_dict["page_to"] = page_to
        if score is not UNSET:
            field_dict["score"] = score
        if mode is not UNSET:
            field_dict["mode"] = mode
        if filing_type is not UNSET:
            field_dict["filing_type"] = filing_type
        if released_at is not UNSET:
            field_dict["released_at"] = released_at
        if fiscal_year is not UNSET:
            field_dict["fiscal_year"] = fiscal_year
        if text_rank is not UNSET:
            field_dict["text_rank"] = text_rank
        if vector_rank is not UNSET:
            field_dict["vector_rank"] = vector_rank

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        chunk_id = d.pop("chunk_id")

        filing_id = d.pop("filing_id")

        filing_title = d.pop("filing_title")

        company_name = d.pop("company_name")

        company_slug = d.pop("company_slug")

        section_path = cast(list[str], d.pop("section_path"))


        char_start = d.pop("char_start")

        snippet = d.pop("snippet")

        rank = d.pop("rank")

        def _parse_page_from(data: object) -> Union[None, Unset, int]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, int], data)

        page_from = _parse_page_from(d.pop("page_from", UNSET))


        def _parse_page_to(data: object) -> Union[None, Unset, int]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, int], data)

        page_to = _parse_page_to(d.pop("page_to", UNSET))


        score = d.pop("score", UNSET)

        mode = d.pop("mode", UNSET)

        def _parse_filing_type(data: object) -> Union[None, Unset, str]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, str], data)

        filing_type = _parse_filing_type(d.pop("filing_type", UNSET))


        def _parse_released_at(data: object) -> Union[None, Unset, str]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, str], data)

        released_at = _parse_released_at(d.pop("released_at", UNSET))


        def _parse_fiscal_year(data: object) -> Union[None, Unset, int]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, int], data)

        fiscal_year = _parse_fiscal_year(d.pop("fiscal_year", UNSET))


        def _parse_text_rank(data: object) -> Union[None, Unset, int]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, int], data)

        text_rank = _parse_text_rank(d.pop("text_rank", UNSET))


        def _parse_vector_rank(data: object) -> Union[None, Unset, int]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, int], data)

        vector_rank = _parse_vector_rank(d.pop("vector_rank", UNSET))


        search_hit_v3 = cls(
            chunk_id=chunk_id,
            filing_id=filing_id,
            filing_title=filing_title,
            company_name=company_name,
            company_slug=company_slug,
            section_path=section_path,
            char_start=char_start,
            snippet=snippet,
            rank=rank,
            page_from=page_from,
            page_to=page_to,
            score=score,
            mode=mode,
            filing_type=filing_type,
            released_at=released_at,
            fiscal_year=fiscal_year,
            text_rank=text_rank,
            vector_rank=vector_rank,
        )


        search_hit_v3.additional_properties = d
        return search_hit_v3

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
