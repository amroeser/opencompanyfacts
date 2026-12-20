from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from ..types import UNSET, Unset
from typing import cast, Union
from typing import Union






T = TypeVar("T", bound="CompanyRow")



@_attrs_define
class CompanyRow:
    """ 
        Attributes:
            id (str):
            slug (str):
            name (str):
            country_code (Union[None, str]):
            country_name (Union[None, str]):
            lei (Union[None, str]):
            industry (Union[None, str]):
            filings (int):
            latest_filing_at (Union[None, str]):
            has_financials (bool):
            has_text (bool):
            ticker (Union[None, Unset, str]):
            logo_url (Union[None, Unset, str]):
     """

    id: str
    slug: str
    name: str
    country_code: Union[None, str]
    country_name: Union[None, str]
    lei: Union[None, str]
    industry: Union[None, str]
    filings: int
    latest_filing_at: Union[None, str]
    has_financials: bool
    has_text: bool
    ticker: Union[None, Unset, str] = UNSET
    logo_url: Union[None, Unset, str] = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        id = self.id

        slug = self.slug

        name = self.name

        country_code: Union[None, str]
        country_code = self.country_code

        country_name: Union[None, str]
        country_name = self.country_name

        lei: Union[None, str]
        lei = self.lei

        industry: Union[None, str]
        industry = self.industry

        filings = self.filings

        latest_filing_at: Union[None, str]
        latest_filing_at = self.latest_filing_at

        has_financials = self.has_financials

        has_text = self.has_text

        ticker: Union[None, Unset, str]
        if isinstance(self.ticker, Unset):
            ticker = UNSET
        else:
            ticker = self.ticker

        logo_url: Union[None, Unset, str]
        if isinstance(self.logo_url, Unset):
            logo_url = UNSET
        else:
            logo_url = self.logo_url


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "id": id,
            "slug": slug,
            "name": name,
            "country_code": country_code,
            "country_name": country_name,
            "lei": lei,
            "industry": industry,
            "filings": filings,
            "latest_filing_at": latest_filing_at,
            "has_financials": has_financials,
            "has_text": has_text,
        })
        if ticker is not UNSET:
            field_dict["ticker"] = ticker
        if logo_url is not UNSET:
            field_dict["logo_url"] = logo_url

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        id = d.pop("id")

        slug = d.pop("slug")

        name = d.pop("name")

        def _parse_country_code(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        country_code = _parse_country_code(d.pop("country_code"))


        def _parse_country_name(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        country_name = _parse_country_name(d.pop("country_name"))


        def _parse_lei(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        lei = _parse_lei(d.pop("lei"))


        def _parse_industry(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        industry = _parse_industry(d.pop("industry"))


        filings = d.pop("filings")

        def _parse_latest_filing_at(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        latest_filing_at = _parse_latest_filing_at(d.pop("latest_filing_at"))


        has_financials = d.pop("has_financials")

        has_text = d.pop("has_text")

        def _parse_ticker(data: object) -> Union[None, Unset, str]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, str], data)

        ticker = _parse_ticker(d.pop("ticker", UNSET))


        def _parse_logo_url(data: object) -> Union[None, Unset, str]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, str], data)

        logo_url = _parse_logo_url(d.pop("logo_url", UNSET))


        company_row = cls(
            id=id,
            slug=slug,
            name=name,
            country_code=country_code,
            country_name=country_name,
            lei=lei,
            industry=industry,
            filings=filings,
            latest_filing_at=latest_filing_at,
            has_financials=has_financials,
            has_text=has_text,
            ticker=ticker,
            logo_url=logo_url,
        )


        company_row.additional_properties = d
        return company_row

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
