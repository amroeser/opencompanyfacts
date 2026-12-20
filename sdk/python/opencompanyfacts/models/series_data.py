from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from typing import cast
from typing import cast, Union






T = TypeVar("T", bound="SeriesData")



@_attrs_define
class SeriesData:
    """ 
        Attributes:
            id (str):
            label (str):
            unit (str):
            frequency (str):
            source (str):
            source_key (str):
            source_url (str):
            licence (str):
            country (Union[None, str]):
            indicator (Union[None, str]):
            is_derived (bool):
            projection_from (Union[None, str]):
            notes (Union[None, str]):
            latest_period (Union[None, str]):
            latest_value (Union[None, float]):
            previous_period (Union[None, str]):
            previous_value (Union[None, float]):
            observations_count (int):
            updated_at (Union[None, str]):
            observations (list[list[Union[float, str]]]):
     """

    id: str
    label: str
    unit: str
    frequency: str
    source: str
    source_key: str
    source_url: str
    licence: str
    country: Union[None, str]
    indicator: Union[None, str]
    is_derived: bool
    projection_from: Union[None, str]
    notes: Union[None, str]
    latest_period: Union[None, str]
    latest_value: Union[None, float]
    previous_period: Union[None, str]
    previous_value: Union[None, float]
    observations_count: int
    updated_at: Union[None, str]
    observations: list[list[Union[float, str]]]
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        id = self.id

        label = self.label

        unit = self.unit

        frequency = self.frequency

        source = self.source

        source_key = self.source_key

        source_url = self.source_url

        licence = self.licence

        country: Union[None, str]
        country = self.country

        indicator: Union[None, str]
        indicator = self.indicator

        is_derived = self.is_derived

        projection_from: Union[None, str]
        projection_from = self.projection_from

        notes: Union[None, str]
        notes = self.notes

        latest_period: Union[None, str]
        latest_period = self.latest_period

        latest_value: Union[None, float]
        latest_value = self.latest_value

        previous_period: Union[None, str]
        previous_period = self.previous_period

        previous_value: Union[None, float]
        previous_value = self.previous_value

        observations_count = self.observations_count

        updated_at: Union[None, str]
        updated_at = self.updated_at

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
            "source_key": source_key,
            "source_url": source_url,
            "licence": licence,
            "country": country,
            "indicator": indicator,
            "is_derived": is_derived,
            "projection_from": projection_from,
            "notes": notes,
            "latest_period": latest_period,
            "latest_value": latest_value,
            "previous_period": previous_period,
            "previous_value": previous_value,
            "observations_count": observations_count,
            "updated_at": updated_at,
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

        source_key = d.pop("source_key")

        source_url = d.pop("source_url")

        licence = d.pop("licence")

        def _parse_country(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        country = _parse_country(d.pop("country"))


        def _parse_indicator(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        indicator = _parse_indicator(d.pop("indicator"))


        is_derived = d.pop("is_derived")

        def _parse_projection_from(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        projection_from = _parse_projection_from(d.pop("projection_from"))


        def _parse_notes(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        notes = _parse_notes(d.pop("notes"))


        def _parse_latest_period(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        latest_period = _parse_latest_period(d.pop("latest_period"))


        def _parse_latest_value(data: object) -> Union[None, float]:
            if data is None:
                return data
            return cast(Union[None, float], data)

        latest_value = _parse_latest_value(d.pop("latest_value"))


        def _parse_previous_period(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        previous_period = _parse_previous_period(d.pop("previous_period"))


        def _parse_previous_value(data: object) -> Union[None, float]:
            if data is None:
                return data
            return cast(Union[None, float], data)

        previous_value = _parse_previous_value(d.pop("previous_value"))


        observations_count = d.pop("observations_count")

        def _parse_updated_at(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        updated_at = _parse_updated_at(d.pop("updated_at"))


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


        series_data = cls(
            id=id,
            label=label,
            unit=unit,
            frequency=frequency,
            source=source,
            source_key=source_key,
            source_url=source_url,
            licence=licence,
            country=country,
            indicator=indicator,
            is_derived=is_derived,
            projection_from=projection_from,
            notes=notes,
            latest_period=latest_period,
            latest_value=latest_value,
            previous_period=previous_period,
            previous_value=previous_value,
            observations_count=observations_count,
            updated_at=updated_at,
            observations=observations,
        )


        series_data.additional_properties = d
        return series_data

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
