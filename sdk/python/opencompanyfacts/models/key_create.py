from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from ..models.key_create_tier import KeyCreateTier
from ..types import UNSET, Unset
from typing import cast
from typing import cast, Union
from typing import Union






T = TypeVar("T", bound="KeyCreate")



@_attrs_define
class KeyCreate:
    """ 
        Attributes:
            name (str): Label, e.g. the project or course.
            owner_email (str): Who the key belongs to. Stored, shown to admins only, never logged.
            tier (Union[Unset, KeyCreateTier]):  Default: KeyCreateTier.STANDARD.
            scopes (Union[Unset, list[str]]):
            rate_limit_per_min (Union[None, Unset, int]): Override of the tier limit.
            daily_quota (Union[None, Unset, int]):
            expires_in_days (Union[None, Unset, int]): Null = never expires (not recommended). Default: 365.
            description (Union[None, Unset, str]):
     """

    name: str
    owner_email: str
    tier: Union[Unset, KeyCreateTier] = KeyCreateTier.STANDARD
    scopes: Union[Unset, list[str]] = UNSET
    rate_limit_per_min: Union[None, Unset, int] = UNSET
    daily_quota: Union[None, Unset, int] = UNSET
    expires_in_days: Union[None, Unset, int] = 365
    description: Union[None, Unset, str] = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        name = self.name

        owner_email = self.owner_email

        tier: Union[Unset, str] = UNSET
        if not isinstance(self.tier, Unset):
            tier = self.tier.value


        scopes: Union[Unset, list[str]] = UNSET
        if not isinstance(self.scopes, Unset):
            scopes = self.scopes



        rate_limit_per_min: Union[None, Unset, int]
        if isinstance(self.rate_limit_per_min, Unset):
            rate_limit_per_min = UNSET
        else:
            rate_limit_per_min = self.rate_limit_per_min

        daily_quota: Union[None, Unset, int]
        if isinstance(self.daily_quota, Unset):
            daily_quota = UNSET
        else:
            daily_quota = self.daily_quota

        expires_in_days: Union[None, Unset, int]
        if isinstance(self.expires_in_days, Unset):
            expires_in_days = UNSET
        else:
            expires_in_days = self.expires_in_days

        description: Union[None, Unset, str]
        if isinstance(self.description, Unset):
            description = UNSET
        else:
            description = self.description


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "name": name,
            "owner_email": owner_email,
        })
        if tier is not UNSET:
            field_dict["tier"] = tier
        if scopes is not UNSET:
            field_dict["scopes"] = scopes
        if rate_limit_per_min is not UNSET:
            field_dict["rate_limit_per_min"] = rate_limit_per_min
        if daily_quota is not UNSET:
            field_dict["daily_quota"] = daily_quota
        if expires_in_days is not UNSET:
            field_dict["expires_in_days"] = expires_in_days
        if description is not UNSET:
            field_dict["description"] = description

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        name = d.pop("name")

        owner_email = d.pop("owner_email")

        _tier = d.pop("tier", UNSET)
        tier: Union[Unset, KeyCreateTier]
        if isinstance(_tier,  Unset):
            tier = UNSET
        else:
            tier = KeyCreateTier(_tier)




        scopes = cast(list[str], d.pop("scopes", UNSET))


        def _parse_rate_limit_per_min(data: object) -> Union[None, Unset, int]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, int], data)

        rate_limit_per_min = _parse_rate_limit_per_min(d.pop("rate_limit_per_min", UNSET))


        def _parse_daily_quota(data: object) -> Union[None, Unset, int]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, int], data)

        daily_quota = _parse_daily_quota(d.pop("daily_quota", UNSET))


        def _parse_expires_in_days(data: object) -> Union[None, Unset, int]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, int], data)

        expires_in_days = _parse_expires_in_days(d.pop("expires_in_days", UNSET))


        def _parse_description(data: object) -> Union[None, Unset, str]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, str], data)

        description = _parse_description(d.pop("description", UNSET))


        key_create = cls(
            name=name,
            owner_email=owner_email,
            tier=tier,
            scopes=scopes,
            rate_limit_per_min=rate_limit_per_min,
            daily_quota=daily_quota,
            expires_in_days=expires_in_days,
            description=description,
        )


        key_create.additional_properties = d
        return key_create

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
