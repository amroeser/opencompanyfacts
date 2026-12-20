from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from ..types import UNSET, Unset
from typing import cast
from typing import cast, Union
from typing import Union






T = TypeVar("T", bound="WebhookEventFilter")



@_attrs_define
class WebhookEventFilter:
    """ Optional filter; each field applies to the events that carry it (GET /v1/admin/webhooks/events), others pass.

        Attributes:
            company_ids (Union[Unset, list[str]]):
            countries (Union[Unset, list[str]]):
            types (Union[Unset, list[str]]): filing type codes, e.g. AR, IR
            indices (Union[Unset, list[str]]): index codes the company belongs to, e.g. DAX
            min_importance (Union[None, Unset, int]): news.story.important: own importance threshold
            min_z (Union[None, Unset, float]): price_move.*: at least this |excess return / volatility|
            datasets (Union[Unset, list[str]]): data.health.alarm: data kinds, e.g. prices
     """

    company_ids: Union[Unset, list[str]] = UNSET
    countries: Union[Unset, list[str]] = UNSET
    types: Union[Unset, list[str]] = UNSET
    indices: Union[Unset, list[str]] = UNSET
    min_importance: Union[None, Unset, int] = UNSET
    min_z: Union[None, Unset, float] = UNSET
    datasets: Union[Unset, list[str]] = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        company_ids: Union[Unset, list[str]] = UNSET
        if not isinstance(self.company_ids, Unset):
            company_ids = self.company_ids



        countries: Union[Unset, list[str]] = UNSET
        if not isinstance(self.countries, Unset):
            countries = self.countries



        types: Union[Unset, list[str]] = UNSET
        if not isinstance(self.types, Unset):
            types = self.types



        indices: Union[Unset, list[str]] = UNSET
        if not isinstance(self.indices, Unset):
            indices = self.indices



        min_importance: Union[None, Unset, int]
        if isinstance(self.min_importance, Unset):
            min_importance = UNSET
        else:
            min_importance = self.min_importance

        min_z: Union[None, Unset, float]
        if isinstance(self.min_z, Unset):
            min_z = UNSET
        else:
            min_z = self.min_z

        datasets: Union[Unset, list[str]] = UNSET
        if not isinstance(self.datasets, Unset):
            datasets = self.datasets




        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
        })
        if company_ids is not UNSET:
            field_dict["company_ids"] = company_ids
        if countries is not UNSET:
            field_dict["countries"] = countries
        if types is not UNSET:
            field_dict["types"] = types
        if indices is not UNSET:
            field_dict["indices"] = indices
        if min_importance is not UNSET:
            field_dict["min_importance"] = min_importance
        if min_z is not UNSET:
            field_dict["min_z"] = min_z
        if datasets is not UNSET:
            field_dict["datasets"] = datasets

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        company_ids = cast(list[str], d.pop("company_ids", UNSET))


        countries = cast(list[str], d.pop("countries", UNSET))


        types = cast(list[str], d.pop("types", UNSET))


        indices = cast(list[str], d.pop("indices", UNSET))


        def _parse_min_importance(data: object) -> Union[None, Unset, int]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, int], data)

        min_importance = _parse_min_importance(d.pop("min_importance", UNSET))


        def _parse_min_z(data: object) -> Union[None, Unset, float]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, float], data)

        min_z = _parse_min_z(d.pop("min_z", UNSET))


        datasets = cast(list[str], d.pop("datasets", UNSET))


        webhook_event_filter = cls(
            company_ids=company_ids,
            countries=countries,
            types=types,
            indices=indices,
            min_importance=min_importance,
            min_z=min_z,
            datasets=datasets,
        )


        webhook_event_filter.additional_properties = d
        return webhook_event_filter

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
