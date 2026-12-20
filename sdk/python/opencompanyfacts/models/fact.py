from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from typing import cast
from typing import cast, Union

if TYPE_CHECKING:
  from ..models.fact_dimensions import FactDimensions





T = TypeVar("T", bound="Fact")



@_attrs_define
class Fact:
    """ 
        Attributes:
            taxonomy (str):
            concept (str):
            period_start (Union[None, str]):
            period_end (str):
            instant (bool):
            dimensions (FactDimensions):
            unit (str):
            value (Union[None, float]):
            decimals (Union[None, int]):
            is_extension (bool):
            filing_id (str):
     """

    taxonomy: str
    concept: str
    period_start: Union[None, str]
    period_end: str
    instant: bool
    dimensions: 'FactDimensions'
    unit: str
    value: Union[None, float]
    decimals: Union[None, int]
    is_extension: bool
    filing_id: str
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        from ..models.fact_dimensions import FactDimensions
        taxonomy = self.taxonomy

        concept = self.concept

        period_start: Union[None, str]
        period_start = self.period_start

        period_end = self.period_end

        instant = self.instant

        dimensions = self.dimensions.to_dict()

        unit = self.unit

        value: Union[None, float]
        value = self.value

        decimals: Union[None, int]
        decimals = self.decimals

        is_extension = self.is_extension

        filing_id = self.filing_id


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "taxonomy": taxonomy,
            "concept": concept,
            "period_start": period_start,
            "period_end": period_end,
            "instant": instant,
            "dimensions": dimensions,
            "unit": unit,
            "value": value,
            "decimals": decimals,
            "is_extension": is_extension,
            "filing_id": filing_id,
        })

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.fact_dimensions import FactDimensions
        d = dict(src_dict)
        taxonomy = d.pop("taxonomy")

        concept = d.pop("concept")

        def _parse_period_start(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        period_start = _parse_period_start(d.pop("period_start"))


        period_end = d.pop("period_end")

        instant = d.pop("instant")

        dimensions = FactDimensions.from_dict(d.pop("dimensions"))




        unit = d.pop("unit")

        def _parse_value(data: object) -> Union[None, float]:
            if data is None:
                return data
            return cast(Union[None, float], data)

        value = _parse_value(d.pop("value"))


        def _parse_decimals(data: object) -> Union[None, int]:
            if data is None:
                return data
            return cast(Union[None, int], data)

        decimals = _parse_decimals(d.pop("decimals"))


        is_extension = d.pop("is_extension")

        filing_id = d.pop("filing_id")

        fact = cls(
            taxonomy=taxonomy,
            concept=concept,
            period_start=period_start,
            period_end=period_end,
            instant=instant,
            dimensions=dimensions,
            unit=unit,
            value=value,
            decimals=decimals,
            is_extension=is_extension,
            filing_id=filing_id,
        )


        fact.additional_properties = d
        return fact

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
