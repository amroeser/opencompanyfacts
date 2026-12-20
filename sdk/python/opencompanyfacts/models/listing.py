from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from ..types import UNSET, Unset
from typing import cast, Union
from typing import Union






T = TypeVar("T", bound="Listing")



@_attrs_define
class Listing:
    """ 
        Attributes:
            ticker (str):
            mic (Union[None, Unset, str]):
            is_primary (Union[Unset, bool]):  Default: False.
     """

    ticker: str
    mic: Union[None, Unset, str] = UNSET
    is_primary: Union[Unset, bool] = False
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        ticker = self.ticker

        mic: Union[None, Unset, str]
        if isinstance(self.mic, Unset):
            mic = UNSET
        else:
            mic = self.mic

        is_primary = self.is_primary


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "ticker": ticker,
        })
        if mic is not UNSET:
            field_dict["mic"] = mic
        if is_primary is not UNSET:
            field_dict["is_primary"] = is_primary

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        ticker = d.pop("ticker")

        def _parse_mic(data: object) -> Union[None, Unset, str]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, str], data)

        mic = _parse_mic(d.pop("mic", UNSET))


        is_primary = d.pop("is_primary", UNSET)

        listing = cls(
            ticker=ticker,
            mic=mic,
            is_primary=is_primary,
        )


        listing.additional_properties = d
        return listing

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
