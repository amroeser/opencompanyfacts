from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from typing import cast
from typing import cast, Union

if TYPE_CHECKING:
  from ..models.reg_topic_ref import RegTopicRef





T = TypeVar("T", bound="RegItem")



@_attrs_define
class RegItem:
    """ 
        Attributes:
            id (str):
            title (str):
            url (str):
            published_at (str):
            source_key (str):
            source_name (str):
            authority (str):
            jurisdiction (str):
            language (Union[None, str]):
            teaser (Union[None, str]):
            doc_ref (Union[None, str]):
            doc_type (Union[None, str]):
            topics (list['RegTopicRef']):
     """

    id: str
    title: str
    url: str
    published_at: str
    source_key: str
    source_name: str
    authority: str
    jurisdiction: str
    language: Union[None, str]
    teaser: Union[None, str]
    doc_ref: Union[None, str]
    doc_type: Union[None, str]
    topics: list['RegTopicRef']
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        from ..models.reg_topic_ref import RegTopicRef
        id = self.id

        title = self.title

        url = self.url

        published_at = self.published_at

        source_key = self.source_key

        source_name = self.source_name

        authority = self.authority

        jurisdiction = self.jurisdiction

        language: Union[None, str]
        language = self.language

        teaser: Union[None, str]
        teaser = self.teaser

        doc_ref: Union[None, str]
        doc_ref = self.doc_ref

        doc_type: Union[None, str]
        doc_type = self.doc_type

        topics = []
        for topics_item_data in self.topics:
            topics_item = topics_item_data.to_dict()
            topics.append(topics_item)




        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "id": id,
            "title": title,
            "url": url,
            "published_at": published_at,
            "source_key": source_key,
            "source_name": source_name,
            "authority": authority,
            "jurisdiction": jurisdiction,
            "language": language,
            "teaser": teaser,
            "doc_ref": doc_ref,
            "doc_type": doc_type,
            "topics": topics,
        })

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.reg_topic_ref import RegTopicRef
        d = dict(src_dict)
        id = d.pop("id")

        title = d.pop("title")

        url = d.pop("url")

        published_at = d.pop("published_at")

        source_key = d.pop("source_key")

        source_name = d.pop("source_name")

        authority = d.pop("authority")

        jurisdiction = d.pop("jurisdiction")

        def _parse_language(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        language = _parse_language(d.pop("language"))


        def _parse_teaser(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        teaser = _parse_teaser(d.pop("teaser"))


        def _parse_doc_ref(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        doc_ref = _parse_doc_ref(d.pop("doc_ref"))


        def _parse_doc_type(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        doc_type = _parse_doc_type(d.pop("doc_type"))


        topics = []
        _topics = d.pop("topics")
        for topics_item_data in (_topics):
            topics_item = RegTopicRef.from_dict(topics_item_data)



            topics.append(topics_item)


        reg_item = cls(
            id=id,
            title=title,
            url=url,
            published_at=published_at,
            source_key=source_key,
            source_name=source_name,
            authority=authority,
            jurisdiction=jurisdiction,
            language=language,
            teaser=teaser,
            doc_ref=doc_ref,
            doc_type=doc_type,
            topics=topics,
        )


        reg_item.additional_properties = d
        return reg_item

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
