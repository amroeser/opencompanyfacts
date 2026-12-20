from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from typing import cast
from typing import cast, Union

if TYPE_CHECKING:
  from ..models.series_data import SeriesData
  from ..models.indicator import Indicator





T = TypeVar("T", bound="Compare")



@_attrs_define
class Compare:
    """ 
        Attributes:
            indicator (Indicator):
            start (Union[None, str]):
            series (list['SeriesData']):
            missing (list[str]):
     """

    indicator: 'Indicator'
    start: Union[None, str]
    series: list['SeriesData']
    missing: list[str]
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        from ..models.series_data import SeriesData
        from ..models.indicator import Indicator
        indicator = self.indicator.to_dict()

        start: Union[None, str]
        start = self.start

        series = []
        for series_item_data in self.series:
            series_item = series_item_data.to_dict()
            series.append(series_item)



        missing = self.missing




        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "indicator": indicator,
            "start": start,
            "series": series,
            "missing": missing,
        })

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.series_data import SeriesData
        from ..models.indicator import Indicator
        d = dict(src_dict)
        indicator = Indicator.from_dict(d.pop("indicator"))




        def _parse_start(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        start = _parse_start(d.pop("start"))


        series = []
        _series = d.pop("series")
        for series_item_data in (_series):
            series_item = SeriesData.from_dict(series_item_data)



            series.append(series_item)


        missing = cast(list[str], d.pop("missing"))


        compare = cls(
            indicator=indicator,
            start=start,
            series=series,
            missing=missing,
        )


        compare.additional_properties = d
        return compare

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
