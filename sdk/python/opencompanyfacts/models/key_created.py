from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from ..models.key_created_status import KeyCreatedStatus
from ..types import UNSET, Unset
from typing import cast
from typing import cast, Union
from typing import Union






T = TypeVar("T", bound="KeyCreated")



@_attrs_define
class KeyCreated:
    """ 
        Attributes:
            id (str):
            prefix (str): First characters of the key, safe to show and log.
            name (str):
            tier (str):
            scopes (list[str]):
            rate_limit_per_min (Union[None, int]):
            effective_rate_limit_per_min (int):
            daily_quota (Union[None, int]):
            created_at (str):
            expires_at (Union[None, str]):
            last_used_at (Union[None, str]):
            revoked_at (Union[None, str]):
            status (KeyCreatedStatus):
            key (str): The secret. Shown once; store it in an environment variable, never in code.
            owner_email (Union[None, Unset, str]):
            description (Union[None, Unset, str]):
     """

    id: str
    prefix: str
    name: str
    tier: str
    scopes: list[str]
    rate_limit_per_min: Union[None, int]
    effective_rate_limit_per_min: int
    daily_quota: Union[None, int]
    created_at: str
    expires_at: Union[None, str]
    last_used_at: Union[None, str]
    revoked_at: Union[None, str]
    status: KeyCreatedStatus
    key: str
    owner_email: Union[None, Unset, str] = UNSET
    description: Union[None, Unset, str] = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        id = self.id

        prefix = self.prefix

        name = self.name

        tier = self.tier

        scopes = self.scopes



        rate_limit_per_min: Union[None, int]
        rate_limit_per_min = self.rate_limit_per_min

        effective_rate_limit_per_min = self.effective_rate_limit_per_min

        daily_quota: Union[None, int]
        daily_quota = self.daily_quota

        created_at = self.created_at

        expires_at: Union[None, str]
        expires_at = self.expires_at

        last_used_at: Union[None, str]
        last_used_at = self.last_used_at

        revoked_at: Union[None, str]
        revoked_at = self.revoked_at

        status = self.status.value

        key = self.key

        owner_email: Union[None, Unset, str]
        if isinstance(self.owner_email, Unset):
            owner_email = UNSET
        else:
            owner_email = self.owner_email

        description: Union[None, Unset, str]
        if isinstance(self.description, Unset):
            description = UNSET
        else:
            description = self.description


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "id": id,
            "prefix": prefix,
            "name": name,
            "tier": tier,
            "scopes": scopes,
            "rate_limit_per_min": rate_limit_per_min,
            "effective_rate_limit_per_min": effective_rate_limit_per_min,
            "daily_quota": daily_quota,
            "created_at": created_at,
            "expires_at": expires_at,
            "last_used_at": last_used_at,
            "revoked_at": revoked_at,
            "status": status,
            "key": key,
        })
        if owner_email is not UNSET:
            field_dict["owner_email"] = owner_email
        if description is not UNSET:
            field_dict["description"] = description

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        id = d.pop("id")

        prefix = d.pop("prefix")

        name = d.pop("name")

        tier = d.pop("tier")

        scopes = cast(list[str], d.pop("scopes"))


        def _parse_rate_limit_per_min(data: object) -> Union[None, int]:
            if data is None:
                return data
            return cast(Union[None, int], data)

        rate_limit_per_min = _parse_rate_limit_per_min(d.pop("rate_limit_per_min"))


        effective_rate_limit_per_min = d.pop("effective_rate_limit_per_min")

        def _parse_daily_quota(data: object) -> Union[None, int]:
            if data is None:
                return data
            return cast(Union[None, int], data)

        daily_quota = _parse_daily_quota(d.pop("daily_quota"))


        created_at = d.pop("created_at")

        def _parse_expires_at(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        expires_at = _parse_expires_at(d.pop("expires_at"))


        def _parse_last_used_at(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        last_used_at = _parse_last_used_at(d.pop("last_used_at"))


        def _parse_revoked_at(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        revoked_at = _parse_revoked_at(d.pop("revoked_at"))


        status = KeyCreatedStatus(d.pop("status"))




        key = d.pop("key")

        def _parse_owner_email(data: object) -> Union[None, Unset, str]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, str], data)

        owner_email = _parse_owner_email(d.pop("owner_email", UNSET))


        def _parse_description(data: object) -> Union[None, Unset, str]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, str], data)

        description = _parse_description(d.pop("description", UNSET))


        key_created = cls(
            id=id,
            prefix=prefix,
            name=name,
            tier=tier,
            scopes=scopes,
            rate_limit_per_min=rate_limit_per_min,
            effective_rate_limit_per_min=effective_rate_limit_per_min,
            daily_quota=daily_quota,
            created_at=created_at,
            expires_at=expires_at,
            last_used_at=last_used_at,
            revoked_at=revoked_at,
            status=status,
            key=key,
            owner_email=owner_email,
            description=description,
        )


        key_created.additional_properties = d
        return key_created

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
