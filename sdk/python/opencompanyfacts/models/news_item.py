from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from typing import cast, Union






T = TypeVar("T", bound="NewsItem")



@_attrs_define
class NewsItem:
    """ 
        Attributes:
            id (str):
            company_id (str):
            company_name (str):
            company_slug (str):
            source_key (str):
            source_name (str):
            title (str):
            url (str):
            published_at (str):
            language (Union[None, str]):
            description (Union[None, str]):
            match_confidence (float):
     """

    id: str
    company_id: str
    company_name: str
    company_slug: str
    source_key: str
    source_name: str
    title: str
    url: str
    published_at: str
    language: Union[None, str]
    description: Union[None, str]
    match_confidence: float
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        id = self.id

        company_id = self.company_id

        company_name = self.company_name

        company_slug = self.company_slug

        source_key = self.source_key

        source_name = self.source_name

        title = self.title

        url = self.url

        published_at = self.published_at

        language: Union[None, str]
        language = self.language

        description: Union[None, str]
        description = self.description

        match_confidence = self.match_confidence


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "id": id,
            "company_id": company_id,
            "company_name": company_name,
            "company_slug": company_slug,
            "source_key": source_key,
            "source_name": source_name,
            "title": title,
            "url": url,
            "published_at": published_at,
            "language": language,
            "description": description,
            "match_confidence": match_confidence,
        })

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        id = d.pop("id")

        company_id = d.pop("company_id")

        company_name = d.pop("company_name")

        company_slug = d.pop("company_slug")

        source_key = d.pop("source_key")

        source_name = d.pop("source_name")

        title = d.pop("title")

        url = d.pop("url")

        published_at = d.pop("published_at")

        def _parse_language(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        language = _parse_language(d.pop("language"))


        def _parse_description(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        description = _parse_description(d.pop("description"))


        match_confidence = d.pop("match_confidence")

        news_item = cls(
            id=id,
            company_id=company_id,
            company_name=company_name,
            company_slug=company_slug,
            source_key=source_key,
            source_name=source_name,
            title=title,
            url=url,
            published_at=published_at,
            language=language,
            description=description,
            match_confidence=match_confidence,
        )


        news_item.additional_properties = d
        return news_item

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
