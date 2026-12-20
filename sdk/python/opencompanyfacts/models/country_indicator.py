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
  from ..models.series_data import SeriesData
  from ..models.series_ref import SeriesRef
  from ..models.indicator import Indicator





T = TypeVar("T", bound="CountryIndicator")



@_attrs_define
class CountryIndicator:
    """ 
        Attributes:
            indicator (Indicator):
            headline (Union['SeriesData', None]):
            change (Union[None, float]):
            change_kind (Union[None, str]):
            alternatives (list['SeriesRef']):
            inherited_from (Union[None, Unset, str]):
     """

    indicator: 'Indicator'
    headline: Union['SeriesData', None]
    change: Union[None, float]
    change_kind: Union[None, str]
    alternatives: list['SeriesRef']
    inherited_from: Union[None, Unset, str] = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        from ..models.series_data import SeriesData
        from ..models.series_ref import SeriesRef
        from ..models.indicator import Indicator
        indicator = self.indicator.to_dict()

        headline: Union[None, dict[str, Any]]
        if isinstance(self.headline, SeriesData):
            headline = self.headline.to_dict()
        else:
            headline = self.headline

        change: Union[None, float]
        change = self.change

        change_kind: Union[None, str]
        change_kind = self.change_kind

        alternatives = []
        for alternatives_item_data in self.alternatives:
            alternatives_item = alternatives_item_data.to_dict()
            alternatives.append(alternatives_item)



        inherited_from: Union[None, Unset, str]
        if isinstance(self.inherited_from, Unset):
            inherited_from = UNSET
        else:
            inherited_from = self.inherited_from


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "indicator": indicator,
            "headline": headline,
            "change": change,
            "change_kind": change_kind,
            "alternatives": alternatives,
        })
        if inherited_from is not UNSET:
            field_dict["inherited_from"] = inherited_from

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.series_data import SeriesData
        from ..models.series_ref import SeriesRef
        from ..models.indicator import Indicator
        d = dict(src_dict)
        indicator = Indicator.from_dict(d.pop("indicator"))




        def _parse_headline(data: object) -> Union['SeriesData', None]:
            if data is None:
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                headline_type_0 = SeriesData.from_dict(data)



                return headline_type_0
            except: # noqa: E722
                pass
            return cast(Union['SeriesData', None], data)

        headline = _parse_headline(d.pop("headline"))


        def _parse_change(data: object) -> Union[None, float]:
            if data is None:
                return data
            return cast(Union[None, float], data)

        change = _parse_change(d.pop("change"))


        def _parse_change_kind(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        change_kind = _parse_change_kind(d.pop("change_kind"))


        alternatives = []
        _alternatives = d.pop("alternatives")
        for alternatives_item_data in (_alternatives):
            alternatives_item = SeriesRef.from_dict(alternatives_item_data)



            alternatives.append(alternatives_item)


        def _parse_inherited_from(data: object) -> Union[None, Unset, str]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, str], data)

        inherited_from = _parse_inherited_from(d.pop("inherited_from", UNSET))


        country_indicator = cls(
            indicator=indicator,
            headline=headline,
            change=change,
            change_kind=change_kind,
            alternatives=alternatives,
            inherited_from=inherited_from,
        )


        country_indicator.additional_properties = d
        return country_indicator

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
