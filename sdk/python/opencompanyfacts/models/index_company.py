from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from typing import cast
from typing import cast, Union

if TYPE_CHECKING:
  from ..models.index_company_values import IndexCompanyValues





T = TypeVar("T", bound="IndexCompany")



@_attrs_define
class IndexCompany:
    """ 
        Attributes:
            company_id (str):
            slug (str):
            name (str):
            name_as_listed (str):
            ticker (Union[None, str]):
            isin (Union[None, str]):
            country_code (Union[None, str]):
            industry (Union[None, str]):
            oics_sector (Union[None, str]):
            logo_url (Union[None, str]):
            match_method (str):
            match_confidence (float):
            fiscal_year (Union[None, int]):
            currency (Union[None, str]):
            values (IndexCompanyValues):
     """

    company_id: str
    slug: str
    name: str
    name_as_listed: str
    ticker: Union[None, str]
    isin: Union[None, str]
    country_code: Union[None, str]
    industry: Union[None, str]
    oics_sector: Union[None, str]
    logo_url: Union[None, str]
    match_method: str
    match_confidence: float
    fiscal_year: Union[None, int]
    currency: Union[None, str]
    values: 'IndexCompanyValues'
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        from ..models.index_company_values import IndexCompanyValues
        company_id = self.company_id

        slug = self.slug

        name = self.name

        name_as_listed = self.name_as_listed

        ticker: Union[None, str]
        ticker = self.ticker

        isin: Union[None, str]
        isin = self.isin

        country_code: Union[None, str]
        country_code = self.country_code

        industry: Union[None, str]
        industry = self.industry

        oics_sector: Union[None, str]
        oics_sector = self.oics_sector

        logo_url: Union[None, str]
        logo_url = self.logo_url

        match_method = self.match_method

        match_confidence = self.match_confidence

        fiscal_year: Union[None, int]
        fiscal_year = self.fiscal_year

        currency: Union[None, str]
        currency = self.currency

        values = self.values.to_dict()


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "company_id": company_id,
            "slug": slug,
            "name": name,
            "name_as_listed": name_as_listed,
            "ticker": ticker,
            "isin": isin,
            "country_code": country_code,
            "industry": industry,
            "oics_sector": oics_sector,
            "logo_url": logo_url,
            "match_method": match_method,
            "match_confidence": match_confidence,
            "fiscal_year": fiscal_year,
            "currency": currency,
            "values": values,
        })

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.index_company_values import IndexCompanyValues
        d = dict(src_dict)
        company_id = d.pop("company_id")

        slug = d.pop("slug")

        name = d.pop("name")

        name_as_listed = d.pop("name_as_listed")

        def _parse_ticker(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        ticker = _parse_ticker(d.pop("ticker"))


        def _parse_isin(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        isin = _parse_isin(d.pop("isin"))


        def _parse_country_code(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        country_code = _parse_country_code(d.pop("country_code"))


        def _parse_industry(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        industry = _parse_industry(d.pop("industry"))


        def _parse_oics_sector(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        oics_sector = _parse_oics_sector(d.pop("oics_sector"))


        def _parse_logo_url(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        logo_url = _parse_logo_url(d.pop("logo_url"))


        match_method = d.pop("match_method")

        match_confidence = d.pop("match_confidence")

        def _parse_fiscal_year(data: object) -> Union[None, int]:
            if data is None:
                return data
            return cast(Union[None, int], data)

        fiscal_year = _parse_fiscal_year(d.pop("fiscal_year"))


        def _parse_currency(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        currency = _parse_currency(d.pop("currency"))


        values = IndexCompanyValues.from_dict(d.pop("values"))




        index_company = cls(
            company_id=company_id,
            slug=slug,
            name=name,
            name_as_listed=name_as_listed,
            ticker=ticker,
            isin=isin,
            country_code=country_code,
            industry=industry,
            oics_sector=oics_sector,
            logo_url=logo_url,
            match_method=match_method,
            match_confidence=match_confidence,
            fiscal_year=fiscal_year,
            currency=currency,
            values=values,
        )


        index_company.additional_properties = d
        return index_company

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
