from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from typing import cast

if TYPE_CHECKING:
  from ..models.series_ref import SeriesRef
  from ..models.country import Country
  from ..models.country_page_sources_item import CountryPageSourcesItem
  from ..models.country_indicator import CountryIndicator





T = TypeVar("T", bound="CountryPage")



@_attrs_define
class CountryPage:
    """ 
        Attributes:
            country (Country):
            indicators (list['CountryIndicator']):
            other_series (list['SeriesRef']):
            sources (list['CountryPageSourcesItem']):
     """

    country: 'Country'
    indicators: list['CountryIndicator']
    other_series: list['SeriesRef']
    sources: list['CountryPageSourcesItem']
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        from ..models.series_ref import SeriesRef
        from ..models.country import Country
        from ..models.country_page_sources_item import CountryPageSourcesItem
        from ..models.country_indicator import CountryIndicator
        country = self.country.to_dict()

        indicators = []
        for indicators_item_data in self.indicators:
            indicators_item = indicators_item_data.to_dict()
            indicators.append(indicators_item)



        other_series = []
        for other_series_item_data in self.other_series:
            other_series_item = other_series_item_data.to_dict()
            other_series.append(other_series_item)



        sources = []
        for sources_item_data in self.sources:
            sources_item = sources_item_data.to_dict()
            sources.append(sources_item)




        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "country": country,
            "indicators": indicators,
            "other_series": other_series,
            "sources": sources,
        })

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.series_ref import SeriesRef
        from ..models.country import Country
        from ..models.country_page_sources_item import CountryPageSourcesItem
        from ..models.country_indicator import CountryIndicator
        d = dict(src_dict)
        country = Country.from_dict(d.pop("country"))




        indicators = []
        _indicators = d.pop("indicators")
        for indicators_item_data in (_indicators):
            indicators_item = CountryIndicator.from_dict(indicators_item_data)



            indicators.append(indicators_item)


        other_series = []
        _other_series = d.pop("other_series")
        for other_series_item_data in (_other_series):
            other_series_item = SeriesRef.from_dict(other_series_item_data)



            other_series.append(other_series_item)


        sources = []
        _sources = d.pop("sources")
        for sources_item_data in (_sources):
            sources_item = CountryPageSourcesItem.from_dict(sources_item_data)



            sources.append(sources_item)


        country_page = cls(
            country=country,
            indicators=indicators,
            other_series=other_series,
            sources=sources,
        )


        country_page.additional_properties = d
        return country_page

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
