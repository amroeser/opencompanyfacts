from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from typing import cast, Union






T = TypeVar("T", bound="RegSource")



@_attrs_define
class RegSource:
    """ 
        Attributes:
            key (str):
            name (str):
            authority (str):
            jurisdiction (str):
            access_method (str):
            url (Union[None, str]):
            status (str):
            status_detail (Union[None, str]):
            terms_note (Union[None, str]):
            last_fetched_at (Union[None, str]):
            items (int):
     """

    key: str
    name: str
    authority: str
    jurisdiction: str
    access_method: str
    url: Union[None, str]
    status: str
    status_detail: Union[None, str]
    terms_note: Union[None, str]
    last_fetched_at: Union[None, str]
    items: int
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        key = self.key

        name = self.name

        authority = self.authority

        jurisdiction = self.jurisdiction

        access_method = self.access_method

        url: Union[None, str]
        url = self.url

        status = self.status

        status_detail: Union[None, str]
        status_detail = self.status_detail

        terms_note: Union[None, str]
        terms_note = self.terms_note

        last_fetched_at: Union[None, str]
        last_fetched_at = self.last_fetched_at

        items = self.items


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "key": key,
            "name": name,
            "authority": authority,
            "jurisdiction": jurisdiction,
            "access_method": access_method,
            "url": url,
            "status": status,
            "status_detail": status_detail,
            "terms_note": terms_note,
            "last_fetched_at": last_fetched_at,
            "items": items,
        })

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        key = d.pop("key")

        name = d.pop("name")

        authority = d.pop("authority")

        jurisdiction = d.pop("jurisdiction")

        access_method = d.pop("access_method")

        def _parse_url(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        url = _parse_url(d.pop("url"))


        status = d.pop("status")

        def _parse_status_detail(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        status_detail = _parse_status_detail(d.pop("status_detail"))


        def _parse_terms_note(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        terms_note = _parse_terms_note(d.pop("terms_note"))


        def _parse_last_fetched_at(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        last_fetched_at = _parse_last_fetched_at(d.pop("last_fetched_at"))


        items = d.pop("items")

        reg_source = cls(
            key=key,
            name=name,
            authority=authority,
            jurisdiction=jurisdiction,
            access_method=access_method,
            url=url,
            status=status,
            status_detail=status_detail,
            terms_note=terms_note,
            last_fetched_at=last_fetched_at,
            items=items,
        )


        reg_source.additional_properties = d
        return reg_source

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
