from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from ..types import UNSET, Unset
from typing import cast, Union
from typing import Union






T = TypeVar("T", bound="Logo")



@_attrs_define
class Logo:
    """ 
        Attributes:
            url (str):
            licence (Union[None, Unset, str]):
            attribution (Union[None, Unset, str]):
            source_url (Union[None, Unset, str]):
     """

    url: str
    licence: Union[None, Unset, str] = UNSET
    attribution: Union[None, Unset, str] = UNSET
    source_url: Union[None, Unset, str] = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        url = self.url

        licence: Union[None, Unset, str]
        if isinstance(self.licence, Unset):
            licence = UNSET
        else:
            licence = self.licence

        attribution: Union[None, Unset, str]
        if isinstance(self.attribution, Unset):
            attribution = UNSET
        else:
            attribution = self.attribution

        source_url: Union[None, Unset, str]
        if isinstance(self.source_url, Unset):
            source_url = UNSET
        else:
            source_url = self.source_url


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "url": url,
        })
        if licence is not UNSET:
            field_dict["licence"] = licence
        if attribution is not UNSET:
            field_dict["attribution"] = attribution
        if source_url is not UNSET:
            field_dict["source_url"] = source_url

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        url = d.pop("url")

        def _parse_licence(data: object) -> Union[None, Unset, str]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, str], data)

        licence = _parse_licence(d.pop("licence", UNSET))


        def _parse_attribution(data: object) -> Union[None, Unset, str]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, str], data)

        attribution = _parse_attribution(d.pop("attribution", UNSET))


        def _parse_source_url(data: object) -> Union[None, Unset, str]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, str], data)

        source_url = _parse_source_url(d.pop("source_url", UNSET))


        logo = cls(
            url=url,
            licence=licence,
            attribution=attribution,
            source_url=source_url,
        )


        logo.additional_properties = d
        return logo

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
