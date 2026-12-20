from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from typing import cast, Union






T = TypeVar("T", bound="Stats")



@_attrs_define
class Stats:
    """ 
        Attributes:
            filings (int):
            companies (int):
            countries (int):
            sources (int):
            latest_filing_at (Union[None, str]):
     """

    filings: int
    companies: int
    countries: int
    sources: int
    latest_filing_at: Union[None, str]
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        filings = self.filings

        companies = self.companies

        countries = self.countries

        sources = self.sources

        latest_filing_at: Union[None, str]
        latest_filing_at = self.latest_filing_at


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "filings": filings,
            "companies": companies,
            "countries": countries,
            "sources": sources,
            "latest_filing_at": latest_filing_at,
        })

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        filings = d.pop("filings")

        companies = d.pop("companies")

        countries = d.pop("countries")

        sources = d.pop("sources")

        def _parse_latest_filing_at(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        latest_filing_at = _parse_latest_filing_at(d.pop("latest_filing_at"))


        stats = cls(
            filings=filings,
            companies=companies,
            countries=countries,
            sources=sources,
            latest_filing_at=latest_filing_at,
        )


        stats.additional_properties = d
        return stats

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
