from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from dateutil.parser import isoparse
from typing import cast
from typing import cast, Union
import datetime

if TYPE_CHECKING:
  from ..models.delivery_detail_payload import DeliveryDetailPayload
  from ..models.attempt import Attempt





T = TypeVar("T", bound="DeliveryDetail")



@_attrs_define
class DeliveryDetail:
    """ 
        Attributes:
            id (str):
            endpoint_id (str):
            event_id (str):
            event (str):
            status (str):
            attempts (int):
            next_attempt_at (Union[None, datetime.datetime]):
            last_status_code (Union[None, int]):
            last_error (Union[None, str]):
            created_at (datetime.datetime):
            delivered_at (Union[None, datetime.datetime]):
            payload (DeliveryDetailPayload):
            attempt_log (list['Attempt']):
     """

    id: str
    endpoint_id: str
    event_id: str
    event: str
    status: str
    attempts: int
    next_attempt_at: Union[None, datetime.datetime]
    last_status_code: Union[None, int]
    last_error: Union[None, str]
    created_at: datetime.datetime
    delivered_at: Union[None, datetime.datetime]
    payload: 'DeliveryDetailPayload'
    attempt_log: list['Attempt']
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        from ..models.delivery_detail_payload import DeliveryDetailPayload
        from ..models.attempt import Attempt
        id = self.id

        endpoint_id = self.endpoint_id

        event_id = self.event_id

        event = self.event

        status = self.status

        attempts = self.attempts

        next_attempt_at: Union[None, str]
        if isinstance(self.next_attempt_at, datetime.datetime):
            next_attempt_at = self.next_attempt_at.isoformat()
        else:
            next_attempt_at = self.next_attempt_at

        last_status_code: Union[None, int]
        last_status_code = self.last_status_code

        last_error: Union[None, str]
        last_error = self.last_error

        created_at = self.created_at.isoformat()

        delivered_at: Union[None, str]
        if isinstance(self.delivered_at, datetime.datetime):
            delivered_at = self.delivered_at.isoformat()
        else:
            delivered_at = self.delivered_at

        payload = self.payload.to_dict()

        attempt_log = []
        for attempt_log_item_data in self.attempt_log:
            attempt_log_item = attempt_log_item_data.to_dict()
            attempt_log.append(attempt_log_item)




        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "id": id,
            "endpoint_id": endpoint_id,
            "event_id": event_id,
            "event": event,
            "status": status,
            "attempts": attempts,
            "next_attempt_at": next_attempt_at,
            "last_status_code": last_status_code,
            "last_error": last_error,
            "created_at": created_at,
            "delivered_at": delivered_at,
            "payload": payload,
            "attempt_log": attempt_log,
        })

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.delivery_detail_payload import DeliveryDetailPayload
        from ..models.attempt import Attempt
        d = dict(src_dict)
        id = d.pop("id")

        endpoint_id = d.pop("endpoint_id")

        event_id = d.pop("event_id")

        event = d.pop("event")

        status = d.pop("status")

        attempts = d.pop("attempts")

        def _parse_next_attempt_at(data: object) -> Union[None, datetime.datetime]:
            if data is None:
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                next_attempt_at_type_0 = isoparse(data)



                return next_attempt_at_type_0
            except: # noqa: E722
                pass
            return cast(Union[None, datetime.datetime], data)

        next_attempt_at = _parse_next_attempt_at(d.pop("next_attempt_at"))


        def _parse_last_status_code(data: object) -> Union[None, int]:
            if data is None:
                return data
            return cast(Union[None, int], data)

        last_status_code = _parse_last_status_code(d.pop("last_status_code"))


        def _parse_last_error(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        last_error = _parse_last_error(d.pop("last_error"))


        created_at = isoparse(d.pop("created_at"))




        def _parse_delivered_at(data: object) -> Union[None, datetime.datetime]:
            if data is None:
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                delivered_at_type_0 = isoparse(data)



                return delivered_at_type_0
            except: # noqa: E722
                pass
            return cast(Union[None, datetime.datetime], data)

        delivered_at = _parse_delivered_at(d.pop("delivered_at"))


        payload = DeliveryDetailPayload.from_dict(d.pop("payload"))




        attempt_log = []
        _attempt_log = d.pop("attempt_log")
        for attempt_log_item_data in (_attempt_log):
            attempt_log_item = Attempt.from_dict(attempt_log_item_data)



            attempt_log.append(attempt_log_item)


        delivery_detail = cls(
            id=id,
            endpoint_id=endpoint_id,
            event_id=event_id,
            event=event,
            status=status,
            attempts=attempts,
            next_attempt_at=next_attempt_at,
            last_status_code=last_status_code,
            last_error=last_error,
            created_at=created_at,
            delivered_at=delivered_at,
            payload=payload,
            attempt_log=attempt_log,
        )


        delivery_detail.additional_properties = d
        return delivery_detail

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
