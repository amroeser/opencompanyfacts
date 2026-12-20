from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from ..types import UNSET, Unset
from typing import cast
from typing import cast, Union
from typing import Union

if TYPE_CHECKING:
  from ..models.usage_row import UsageRow





T = TypeVar("T", bound="Usage")



@_attrs_define
class Usage:
    """ 
        Attributes:
            identity (str):
            days (int):
            requests (int):
            errors (int):
            today (int):
            rows (list['UsageRow']):
            daily_quota (Union[None, Unset, int]):
     """

    identity: str
    days: int
    requests: int
    errors: int
    today: int
    rows: list['UsageRow']
    daily_quota: Union[None, Unset, int] = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        from ..models.usage_row import UsageRow
        identity = self.identity

        days = self.days

        requests = self.requests

        errors = self.errors

        today = self.today

        rows = []
        for rows_item_data in self.rows:
            rows_item = rows_item_data.to_dict()
            rows.append(rows_item)



        daily_quota: Union[None, Unset, int]
        if isinstance(self.daily_quota, Unset):
            daily_quota = UNSET
        else:
            daily_quota = self.daily_quota


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "identity": identity,
            "days": days,
            "requests": requests,
            "errors": errors,
            "today": today,
            "rows": rows,
        })
        if daily_quota is not UNSET:
            field_dict["daily_quota"] = daily_quota

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.usage_row import UsageRow
        d = dict(src_dict)
        identity = d.pop("identity")

        days = d.pop("days")

        requests = d.pop("requests")

        errors = d.pop("errors")

        today = d.pop("today")

        rows = []
        _rows = d.pop("rows")
        for rows_item_data in (_rows):
            rows_item = UsageRow.from_dict(rows_item_data)



            rows.append(rows_item)


        def _parse_daily_quota(data: object) -> Union[None, Unset, int]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, int], data)

        daily_quota = _parse_daily_quota(d.pop("daily_quota", UNSET))


        usage = cls(
            identity=identity,
            days=days,
            requests=requests,
            errors=errors,
            today=today,
            rows=rows,
            daily_quota=daily_quota,
        )


        usage.additional_properties = d
        return usage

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
