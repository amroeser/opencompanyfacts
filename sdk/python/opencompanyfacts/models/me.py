from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from typing import cast
from typing import cast, Union






T = TypeVar("T", bound="Me")



@_attrs_define
class Me:
    """ 
        Attributes:
            prefix (str):
            name (str):
            tier (str):
            scopes (list[str]):
            rate_limit_per_min (int):
            daily_quota (Union[None, int]):
            used_today (int):
     """

    prefix: str
    name: str
    tier: str
    scopes: list[str]
    rate_limit_per_min: int
    daily_quota: Union[None, int]
    used_today: int
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        prefix = self.prefix

        name = self.name

        tier = self.tier

        scopes = self.scopes



        rate_limit_per_min = self.rate_limit_per_min

        daily_quota: Union[None, int]
        daily_quota = self.daily_quota

        used_today = self.used_today


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "prefix": prefix,
            "name": name,
            "tier": tier,
            "scopes": scopes,
            "rate_limit_per_min": rate_limit_per_min,
            "daily_quota": daily_quota,
            "used_today": used_today,
        })

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        prefix = d.pop("prefix")

        name = d.pop("name")

        tier = d.pop("tier")

        scopes = cast(list[str], d.pop("scopes"))


        rate_limit_per_min = d.pop("rate_limit_per_min")

        def _parse_daily_quota(data: object) -> Union[None, int]:
            if data is None:
                return data
            return cast(Union[None, int], data)

        daily_quota = _parse_daily_quota(d.pop("daily_quota"))


        used_today = d.pop("used_today")

        me = cls(
            prefix=prefix,
            name=name,
            tier=tier,
            scopes=scopes,
            rate_limit_per_min=rate_limit_per_min,
            daily_quota=daily_quota,
            used_today=used_today,
        )


        me.additional_properties = d
        return me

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
