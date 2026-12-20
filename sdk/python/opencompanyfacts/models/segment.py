from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from ..types import UNSET, Unset
from typing import cast, Union
from typing import Union






T = TypeVar("T", bound="Segment")



@_attrs_define
class Segment:
    """ 
        Attributes:
            name (str):
            enterprise_value (Union[None, Unset, float]):
            multiple (Union[None, Unset, float]):
            value_of_metric (Union[None, Unset, float]):
            metric (Union[None, Unset, str]):
            method (Union[None, Unset, str]):
     """

    name: str
    enterprise_value: Union[None, Unset, float] = UNSET
    multiple: Union[None, Unset, float] = UNSET
    value_of_metric: Union[None, Unset, float] = UNSET
    metric: Union[None, Unset, str] = UNSET
    method: Union[None, Unset, str] = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        name = self.name

        enterprise_value: Union[None, Unset, float]
        if isinstance(self.enterprise_value, Unset):
            enterprise_value = UNSET
        else:
            enterprise_value = self.enterprise_value

        multiple: Union[None, Unset, float]
        if isinstance(self.multiple, Unset):
            multiple = UNSET
        else:
            multiple = self.multiple

        value_of_metric: Union[None, Unset, float]
        if isinstance(self.value_of_metric, Unset):
            value_of_metric = UNSET
        else:
            value_of_metric = self.value_of_metric

        metric: Union[None, Unset, str]
        if isinstance(self.metric, Unset):
            metric = UNSET
        else:
            metric = self.metric

        method: Union[None, Unset, str]
        if isinstance(self.method, Unset):
            method = UNSET
        else:
            method = self.method


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "name": name,
        })
        if enterprise_value is not UNSET:
            field_dict["enterprise_value"] = enterprise_value
        if multiple is not UNSET:
            field_dict["multiple"] = multiple
        if value_of_metric is not UNSET:
            field_dict["value_of_metric"] = value_of_metric
        if metric is not UNSET:
            field_dict["metric"] = metric
        if method is not UNSET:
            field_dict["method"] = method

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        name = d.pop("name")

        def _parse_enterprise_value(data: object) -> Union[None, Unset, float]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, float], data)

        enterprise_value = _parse_enterprise_value(d.pop("enterprise_value", UNSET))


        def _parse_multiple(data: object) -> Union[None, Unset, float]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, float], data)

        multiple = _parse_multiple(d.pop("multiple", UNSET))


        def _parse_value_of_metric(data: object) -> Union[None, Unset, float]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, float], data)

        value_of_metric = _parse_value_of_metric(d.pop("value_of_metric", UNSET))


        def _parse_metric(data: object) -> Union[None, Unset, str]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, str], data)

        metric = _parse_metric(d.pop("metric", UNSET))


        def _parse_method(data: object) -> Union[None, Unset, str]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, str], data)

        method = _parse_method(d.pop("method", UNSET))


        segment = cls(
            name=name,
            enterprise_value=enterprise_value,
            multiple=multiple,
            value_of_metric=value_of_metric,
            metric=metric,
            method=method,
        )


        segment.additional_properties = d
        return segment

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
