from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from typing import cast, Union






T = TypeVar("T", bound="TableHit")



@_attrs_define
class TableHit:
    """ 
        Attributes:
            id (str):
            filing_id (str):
            filing_title (str):
            company_name (str):
            company_slug (str):
            page (Union[None, int]):
            caption (Union[None, str]):
            rank (float):
     """

    id: str
    filing_id: str
    filing_title: str
    company_name: str
    company_slug: str
    page: Union[None, int]
    caption: Union[None, str]
    rank: float
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        id = self.id

        filing_id = self.filing_id

        filing_title = self.filing_title

        company_name = self.company_name

        company_slug = self.company_slug

        page: Union[None, int]
        page = self.page

        caption: Union[None, str]
        caption = self.caption

        rank = self.rank


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "id": id,
            "filing_id": filing_id,
            "filing_title": filing_title,
            "company_name": company_name,
            "company_slug": company_slug,
            "page": page,
            "caption": caption,
            "rank": rank,
        })

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        id = d.pop("id")

        filing_id = d.pop("filing_id")

        filing_title = d.pop("filing_title")

        company_name = d.pop("company_name")

        company_slug = d.pop("company_slug")

        def _parse_page(data: object) -> Union[None, int]:
            if data is None:
                return data
            return cast(Union[None, int], data)

        page = _parse_page(d.pop("page"))


        def _parse_caption(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        caption = _parse_caption(d.pop("caption"))


        rank = d.pop("rank")

        table_hit = cls(
            id=id,
            filing_id=filing_id,
            filing_title=filing_title,
            company_name=company_name,
            company_slug=company_slug,
            page=page,
            caption=caption,
            rank=rank,
        )


        table_hit.additional_properties = d
        return table_hit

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
