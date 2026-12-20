from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from typing import cast
from typing import cast, Union






T = TypeVar("T", bound="MacroSeries")



@_attrs_define
class MacroSeries:
    """ 
        Attributes:
            id (str):
            label (str):
            unit (str):
            frequency (str):
            source (str):
            source_url (str):
            licence (str):
            observations (list[list[Union[float, str]]]):
     """

    id: str
    label: str
    unit: str
    frequency: str
    source: str
    source_url: str
    licence: str
    observations: list[list[Union[float, str]]]
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        id = self.id

        label = self.label

        unit = self.unit

        frequency = self.frequency

        source = self.source

        source_url = self.source_url

        licence = self.licence

        observations = []
        for observations_item_data in self.observations:
            observations_item = []
            for observations_item_item_data in observations_item_data:
                observations_item_item: Union[float, str]
                observations_item_item = observations_item_item_data
                observations_item.append(observations_item_item)


            observations.append(observations_item)




        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "id": id,
            "label": label,
            "unit": unit,
            "frequency": frequency,
            "source": source,
            "source_url": source_url,
            "licence": licence,
            "observations": observations,
        })

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        id = d.pop("id")

        label = d.pop("label")

        unit = d.pop("unit")

        frequency = d.pop("frequency")

        source = d.pop("source")

        source_url = d.pop("source_url")

        licence = d.pop("licence")

        observations = []
        _observations = d.pop("observations")
        for observations_item_data in (_observations):
            observations_item = []
            _observations_item = observations_item_data
            for observations_item_item_data in (_observations_item):
                def _parse_observations_item_item(data: object) -> Union[float, str]:
                    return cast(Union[float, str], data)

                observations_item_item = _parse_observations_item_item(observations_item_item_data)

                observations_item.append(observations_item_item)

            observations.append(observations_item)


        macro_series = cls(
            id=id,
            label=label,
            unit=unit,
            frequency=frequency,
            source=source,
            source_url=source_url,
            licence=licence,
            observations=observations,
        )


        macro_series.additional_properties = d
        return macro_series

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
