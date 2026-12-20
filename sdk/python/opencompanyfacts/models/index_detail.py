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
  from ..models.sector_share import SectorShare
  from ..models.index_detail_medians import IndexDetailMedians
  from ..models.level import Level
  from ..models.index_detail_match_methods import IndexDetailMatchMethods
  from ..models.currency_aggregate import CurrencyAggregate





T = TypeVar("T", bound="IndexDetail")



@_attrs_define
class IndexDetail:
    """ 
        Attributes:
            code (str):
            name (str):
            region (str):
            currency (Union[None, str]):
            members (int):
            members_expected (Union[None, int]):
            with_financials (int):
            source_name (Union[None, str]):
            source_url (Union[None, str]):
            source_licence (Union[None, str]):
            members_as_of (Union[None, str]):
            sectors (list['SectorShare']):
            countries (list['SectorShare']):
            aggregates (list['CurrencyAggregate']):
            medians (IndexDetailMedians):
            match_methods (IndexDetailMatchMethods):
            notes (list[str]):
            level (Union['Level', None, Unset]):
     """

    code: str
    name: str
    region: str
    currency: Union[None, str]
    members: int
    members_expected: Union[None, int]
    with_financials: int
    source_name: Union[None, str]
    source_url: Union[None, str]
    source_licence: Union[None, str]
    members_as_of: Union[None, str]
    sectors: list['SectorShare']
    countries: list['SectorShare']
    aggregates: list['CurrencyAggregate']
    medians: 'IndexDetailMedians'
    match_methods: 'IndexDetailMatchMethods'
    notes: list[str]
    level: Union['Level', None, Unset] = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        from ..models.sector_share import SectorShare
        from ..models.index_detail_medians import IndexDetailMedians
        from ..models.level import Level
        from ..models.index_detail_match_methods import IndexDetailMatchMethods
        from ..models.currency_aggregate import CurrencyAggregate
        code = self.code

        name = self.name

        region = self.region

        currency: Union[None, str]
        currency = self.currency

        members = self.members

        members_expected: Union[None, int]
        members_expected = self.members_expected

        with_financials = self.with_financials

        source_name: Union[None, str]
        source_name = self.source_name

        source_url: Union[None, str]
        source_url = self.source_url

        source_licence: Union[None, str]
        source_licence = self.source_licence

        members_as_of: Union[None, str]
        members_as_of = self.members_as_of

        sectors = []
        for sectors_item_data in self.sectors:
            sectors_item = sectors_item_data.to_dict()
            sectors.append(sectors_item)



        countries = []
        for countries_item_data in self.countries:
            countries_item = countries_item_data.to_dict()
            countries.append(countries_item)



        aggregates = []
        for aggregates_item_data in self.aggregates:
            aggregates_item = aggregates_item_data.to_dict()
            aggregates.append(aggregates_item)



        medians = self.medians.to_dict()

        match_methods = self.match_methods.to_dict()

        notes = self.notes



        level: Union[None, Unset, dict[str, Any]]
        if isinstance(self.level, Unset):
            level = UNSET
        elif isinstance(self.level, Level):
            level = self.level.to_dict()
        else:
            level = self.level


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "code": code,
            "name": name,
            "region": region,
            "currency": currency,
            "members": members,
            "members_expected": members_expected,
            "with_financials": with_financials,
            "source_name": source_name,
            "source_url": source_url,
            "source_licence": source_licence,
            "members_as_of": members_as_of,
            "sectors": sectors,
            "countries": countries,
            "aggregates": aggregates,
            "medians": medians,
            "match_methods": match_methods,
            "notes": notes,
        })
        if level is not UNSET:
            field_dict["level"] = level

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.sector_share import SectorShare
        from ..models.index_detail_medians import IndexDetailMedians
        from ..models.level import Level
        from ..models.index_detail_match_methods import IndexDetailMatchMethods
        from ..models.currency_aggregate import CurrencyAggregate
        d = dict(src_dict)
        code = d.pop("code")

        name = d.pop("name")

        region = d.pop("region")

        def _parse_currency(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        currency = _parse_currency(d.pop("currency"))


        members = d.pop("members")

        def _parse_members_expected(data: object) -> Union[None, int]:
            if data is None:
                return data
            return cast(Union[None, int], data)

        members_expected = _parse_members_expected(d.pop("members_expected"))


        with_financials = d.pop("with_financials")

        def _parse_source_name(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        source_name = _parse_source_name(d.pop("source_name"))


        def _parse_source_url(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        source_url = _parse_source_url(d.pop("source_url"))


        def _parse_source_licence(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        source_licence = _parse_source_licence(d.pop("source_licence"))


        def _parse_members_as_of(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        members_as_of = _parse_members_as_of(d.pop("members_as_of"))


        sectors = []
        _sectors = d.pop("sectors")
        for sectors_item_data in (_sectors):
            sectors_item = SectorShare.from_dict(sectors_item_data)



            sectors.append(sectors_item)


        countries = []
        _countries = d.pop("countries")
        for countries_item_data in (_countries):
            countries_item = SectorShare.from_dict(countries_item_data)



            countries.append(countries_item)


        aggregates = []
        _aggregates = d.pop("aggregates")
        for aggregates_item_data in (_aggregates):
            aggregates_item = CurrencyAggregate.from_dict(aggregates_item_data)



            aggregates.append(aggregates_item)


        medians = IndexDetailMedians.from_dict(d.pop("medians"))




        match_methods = IndexDetailMatchMethods.from_dict(d.pop("match_methods"))




        notes = cast(list[str], d.pop("notes"))


        def _parse_level(data: object) -> Union['Level', None, Unset]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                level_type_0 = Level.from_dict(data)



                return level_type_0
            except: # noqa: E722
                pass
            return cast(Union['Level', None, Unset], data)

        level = _parse_level(d.pop("level", UNSET))


        index_detail = cls(
            code=code,
            name=name,
            region=region,
            currency=currency,
            members=members,
            members_expected=members_expected,
            with_financials=with_financials,
            source_name=source_name,
            source_url=source_url,
            source_licence=source_licence,
            members_as_of=members_as_of,
            sectors=sectors,
            countries=countries,
            aggregates=aggregates,
            medians=medians,
            match_methods=match_methods,
            notes=notes,
            level=level,
        )


        index_detail.additional_properties = d
        return index_detail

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
