from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from ..types import UNSET, Unset
from dateutil.parser import isoparse
from typing import cast
from typing import cast, Union
from typing import Union
import datetime

if TYPE_CHECKING:
  from ..models.webhook_deliveries import WebhookDeliveries
  from ..models.webhook_filter import WebhookFilter





T = TypeVar("T", bound="Webhook")



@_attrs_define
class Webhook:
    """ 
        Attributes:
            id (str):
            url (str):
            events (list[str]):
            filter_ (WebhookFilter):
            description (Union[None, str]):
            active (bool):
            created_by (str):
            created_at (datetime.datetime):
            deliveries (Union[Unset, WebhookDeliveries]):
     """

    id: str
    url: str
    events: list[str]
    filter_: 'WebhookFilter'
    description: Union[None, str]
    active: bool
    created_by: str
    created_at: datetime.datetime
    deliveries: Union[Unset, 'WebhookDeliveries'] = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        from ..models.webhook_deliveries import WebhookDeliveries
        from ..models.webhook_filter import WebhookFilter
        id = self.id

        url = self.url

        events = self.events



        filter_ = self.filter_.to_dict()

        description: Union[None, str]
        description = self.description

        active = self.active

        created_by = self.created_by

        created_at = self.created_at.isoformat()

        deliveries: Union[Unset, dict[str, Any]] = UNSET
        if not isinstance(self.deliveries, Unset):
            deliveries = self.deliveries.to_dict()


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "id": id,
            "url": url,
            "events": events,
            "filter": filter_,
            "description": description,
            "active": active,
            "created_by": created_by,
            "created_at": created_at,
        })
        if deliveries is not UNSET:
            field_dict["deliveries"] = deliveries

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.webhook_deliveries import WebhookDeliveries
        from ..models.webhook_filter import WebhookFilter
        d = dict(src_dict)
        id = d.pop("id")

        url = d.pop("url")

        events = cast(list[str], d.pop("events"))


        filter_ = WebhookFilter.from_dict(d.pop("filter"))




        def _parse_description(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        description = _parse_description(d.pop("description"))


        active = d.pop("active")

        created_by = d.pop("created_by")

        created_at = isoparse(d.pop("created_at"))




        _deliveries = d.pop("deliveries", UNSET)
        deliveries: Union[Unset, WebhookDeliveries]
        if isinstance(_deliveries,  Unset):
            deliveries = UNSET
        else:
            deliveries = WebhookDeliveries.from_dict(_deliveries)




        webhook = cls(
            id=id,
            url=url,
            events=events,
            filter_=filter_,
            description=description,
            active=active,
            created_by=created_by,
            created_at=created_at,
            deliveries=deliveries,
        )


        webhook.additional_properties = d
        return webhook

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
