from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from typing import cast
from typing import cast, Union

if TYPE_CHECKING:
  from ..models.country_headline import CountryHeadline





T = TypeVar("T", bound="Country")



@_attrs_define
class Country:
    """ 
        Attributes:
            code (str):
            name (str):
            iso3 (Union[None, str]):
            region (str):
            groups (list[str]):
            series (int):
            indicators (list[str]):
            headline (CountryHeadline):
     """

    code: str
    name: str
    iso3: Union[None, str]
    region: str
    groups: list[str]
    series: int
    indicators: list[str]
    headline: 'CountryHeadline'
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        from ..models.country_headline import CountryHeadline
        code = self.code

        name = self.name

        iso3: Union[None, str]
        iso3 = self.iso3

        region = self.region

        groups = self.groups



        series = self.series

        indicators = self.indicators



        headline = self.headline.to_dict()


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "code": code,
            "name": name,
            "iso3": iso3,
            "region": region,
            "groups": groups,
            "series": series,
            "indicators": indicators,
            "headline": headline,
        })

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.country_headline import CountryHeadline
        d = dict(src_dict)
        code = d.pop("code")

        name = d.pop("name")

        def _parse_iso3(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        iso3 = _parse_iso3(d.pop("iso3"))


        region = d.pop("region")

        groups = cast(list[str], d.pop("groups"))


        series = d.pop("series")

        indicators = cast(list[str], d.pop("indicators"))


        headline = CountryHeadline.from_dict(d.pop("headline"))




        country = cls(
            code=code,
            name=name,
            iso3=iso3,
            region=region,
            groups=groups,
            series=series,
            indicators=indicators,
            headline=headline,
        )


        country.additional_properties = d
        return country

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
