from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from ..types import UNSET, Unset
from typing import cast, Union
from typing import Union






T = TypeVar("T", bound="CompanySource")



@_attrs_define
class CompanySource:
    """ 
        Attributes:
            key (str):
            name (str):
            role (str):
            filings (Union[Unset, int]):  Default: 0.
            licence (Union[None, Unset, str]):
            url (Union[None, Unset, str]):
     """

    key: str
    name: str
    role: str
    filings: Union[Unset, int] = 0
    licence: Union[None, Unset, str] = UNSET
    url: Union[None, Unset, str] = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        key = self.key

        name = self.name

        role = self.role

        filings = self.filings

        licence: Union[None, Unset, str]
        if isinstance(self.licence, Unset):
            licence = UNSET
        else:
            licence = self.licence

        url: Union[None, Unset, str]
        if isinstance(self.url, Unset):
            url = UNSET
        else:
            url = self.url


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "key": key,
            "name": name,
            "role": role,
        })
        if filings is not UNSET:
            field_dict["filings"] = filings
        if licence is not UNSET:
            field_dict["licence"] = licence
        if url is not UNSET:
            field_dict["url"] = url

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        key = d.pop("key")

        name = d.pop("name")

        role = d.pop("role")

        filings = d.pop("filings", UNSET)

        def _parse_licence(data: object) -> Union[None, Unset, str]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, str], data)

        licence = _parse_licence(d.pop("licence", UNSET))


        def _parse_url(data: object) -> Union[None, Unset, str]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, str], data)

        url = _parse_url(d.pop("url", UNSET))


        company_source = cls(
            key=key,
            name=name,
            role=role,
            filings=filings,
            licence=licence,
            url=url,
        )


        company_source.additional_properties = d
        return company_source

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
