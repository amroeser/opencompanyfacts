from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from ..types import UNSET, Unset
from typing import cast, Union
from typing import Union






T = TypeVar("T", bound="Holder")



@_attrs_define
class Holder:
    """ 
        Attributes:
            manager_cik (str):
            manager_name (str):
            is_curated (bool):
            value_usd (float):
            shares (Union[None, float]):
            share_of_13f_value (Union[None, float]):
            change_shares (Union[None, Unset, float]):
     """

    manager_cik: str
    manager_name: str
    is_curated: bool
    value_usd: float
    shares: Union[None, float]
    share_of_13f_value: Union[None, float]
    change_shares: Union[None, Unset, float] = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        manager_cik = self.manager_cik

        manager_name = self.manager_name

        is_curated = self.is_curated

        value_usd = self.value_usd

        shares: Union[None, float]
        shares = self.shares

        share_of_13f_value: Union[None, float]
        share_of_13f_value = self.share_of_13f_value

        change_shares: Union[None, Unset, float]
        if isinstance(self.change_shares, Unset):
            change_shares = UNSET
        else:
            change_shares = self.change_shares


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "manager_cik": manager_cik,
            "manager_name": manager_name,
            "is_curated": is_curated,
            "value_usd": value_usd,
            "shares": shares,
            "share_of_13f_value": share_of_13f_value,
        })
        if change_shares is not UNSET:
            field_dict["change_shares"] = change_shares

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        manager_cik = d.pop("manager_cik")

        manager_name = d.pop("manager_name")

        is_curated = d.pop("is_curated")

        value_usd = d.pop("value_usd")

        def _parse_shares(data: object) -> Union[None, float]:
            if data is None:
                return data
            return cast(Union[None, float], data)

        shares = _parse_shares(d.pop("shares"))


        def _parse_share_of_13f_value(data: object) -> Union[None, float]:
            if data is None:
                return data
            return cast(Union[None, float], data)

        share_of_13f_value = _parse_share_of_13f_value(d.pop("share_of_13f_value"))


        def _parse_change_shares(data: object) -> Union[None, Unset, float]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, float], data)

        change_shares = _parse_change_shares(d.pop("change_shares", UNSET))


        holder = cls(
            manager_cik=manager_cik,
            manager_name=manager_name,
            is_curated=is_curated,
            value_usd=value_usd,
            shares=shares,
            share_of_13f_value=share_of_13f_value,
            change_shares=change_shares,
        )


        holder.additional_properties = d
        return holder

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
