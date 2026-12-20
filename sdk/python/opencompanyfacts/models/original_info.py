from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from ..types import UNSET, Unset
from typing import cast, Union
from typing import Union






T = TypeVar("T", bound="OriginalInfo")



@_attrs_define
class OriginalInfo:
    """ 
        Attributes:
            renderable (bool):
            sandbox_url (Union[None, str]):
            name (str):
            mime (str):
            stored (bool):
            reason (Union[None, Unset, str]):
     """

    renderable: bool
    sandbox_url: Union[None, str]
    name: str
    mime: str
    stored: bool
    reason: Union[None, Unset, str] = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        renderable = self.renderable

        sandbox_url: Union[None, str]
        sandbox_url = self.sandbox_url

        name = self.name

        mime = self.mime

        stored = self.stored

        reason: Union[None, Unset, str]
        if isinstance(self.reason, Unset):
            reason = UNSET
        else:
            reason = self.reason


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "renderable": renderable,
            "sandbox_url": sandbox_url,
            "name": name,
            "mime": mime,
            "stored": stored,
        })
        if reason is not UNSET:
            field_dict["reason"] = reason

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        renderable = d.pop("renderable")

        def _parse_sandbox_url(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        sandbox_url = _parse_sandbox_url(d.pop("sandbox_url"))


        name = d.pop("name")

        mime = d.pop("mime")

        stored = d.pop("stored")

        def _parse_reason(data: object) -> Union[None, Unset, str]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, str], data)

        reason = _parse_reason(d.pop("reason", UNSET))


        original_info = cls(
            renderable=renderable,
            sandbox_url=sandbox_url,
            name=name,
            mime=mime,
            stored=stored,
            reason=reason,
        )


        original_info.additional_properties = d
        return original_info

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
