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
  from ..models.company_filings_by_year import CompanyFilingsByYear
  from ..models.listing import Listing
  from ..models.company_source import CompanySource
  from ..models.logo import Logo
  from ..models.industry import Industry





T = TypeVar("T", bound="Company")



@_attrs_define
class Company:
    """ 
        Attributes:
            id (str):
            slug (str):
            name (str):
            legal_name (Union[None, str]):
            country_code (Union[None, str]):
            country_name (Union[None, str]):
            lei (Union[None, str]):
            cik (Union[None, str]):
            description (Union[None, str]):
            listing_status (str):
            filings_count (int):
            filings_by_year (CompanyFilingsByYear):
            latest_annual_report_id (Union[None, str]):
            industry (Union['Industry', None, Unset]):
            sources (Union[Unset, list['CompanySource']]):
            ticker (Union[None, Unset, str]):
            mic (Union[None, Unset, str]):
            isins (Union[Unset, list[str]]):
            figi (Union[None, Unset, str]):
            composite_figi (Union[None, Unset, str]):
            listings (Union[Unset, list['Listing']]):
            homepage_url (Union[None, Unset, str]):
            homepage_source (Union[None, Unset, str]):
            logo (Union['Logo', None, Unset]):
            oics_code (Union[None, Unset, str]):
            oics_confidence (Union[None, Unset, float]):
            oics_method (Union[None, Unset, str]):
            oics_basis (Union[None, Unset, str]):
     """

    id: str
    slug: str
    name: str
    legal_name: Union[None, str]
    country_code: Union[None, str]
    country_name: Union[None, str]
    lei: Union[None, str]
    cik: Union[None, str]
    description: Union[None, str]
    listing_status: str
    filings_count: int
    filings_by_year: 'CompanyFilingsByYear'
    latest_annual_report_id: Union[None, str]
    industry: Union['Industry', None, Unset] = UNSET
    sources: Union[Unset, list['CompanySource']] = UNSET
    ticker: Union[None, Unset, str] = UNSET
    mic: Union[None, Unset, str] = UNSET
    isins: Union[Unset, list[str]] = UNSET
    figi: Union[None, Unset, str] = UNSET
    composite_figi: Union[None, Unset, str] = UNSET
    listings: Union[Unset, list['Listing']] = UNSET
    homepage_url: Union[None, Unset, str] = UNSET
    homepage_source: Union[None, Unset, str] = UNSET
    logo: Union['Logo', None, Unset] = UNSET
    oics_code: Union[None, Unset, str] = UNSET
    oics_confidence: Union[None, Unset, float] = UNSET
    oics_method: Union[None, Unset, str] = UNSET
    oics_basis: Union[None, Unset, str] = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        from ..models.company_filings_by_year import CompanyFilingsByYear
        from ..models.listing import Listing
        from ..models.company_source import CompanySource
        from ..models.logo import Logo
        from ..models.industry import Industry
        id = self.id

        slug = self.slug

        name = self.name

        legal_name: Union[None, str]
        legal_name = self.legal_name

        country_code: Union[None, str]
        country_code = self.country_code

        country_name: Union[None, str]
        country_name = self.country_name

        lei: Union[None, str]
        lei = self.lei

        cik: Union[None, str]
        cik = self.cik

        description: Union[None, str]
        description = self.description

        listing_status = self.listing_status

        filings_count = self.filings_count

        filings_by_year = self.filings_by_year.to_dict()

        latest_annual_report_id: Union[None, str]
        latest_annual_report_id = self.latest_annual_report_id

        industry: Union[None, Unset, dict[str, Any]]
        if isinstance(self.industry, Unset):
            industry = UNSET
        elif isinstance(self.industry, Industry):
            industry = self.industry.to_dict()
        else:
            industry = self.industry

        sources: Union[Unset, list[dict[str, Any]]] = UNSET
        if not isinstance(self.sources, Unset):
            sources = []
            for sources_item_data in self.sources:
                sources_item = sources_item_data.to_dict()
                sources.append(sources_item)



        ticker: Union[None, Unset, str]
        if isinstance(self.ticker, Unset):
            ticker = UNSET
        else:
            ticker = self.ticker

        mic: Union[None, Unset, str]
        if isinstance(self.mic, Unset):
            mic = UNSET
        else:
            mic = self.mic

        isins: Union[Unset, list[str]] = UNSET
        if not isinstance(self.isins, Unset):
            isins = self.isins



        figi: Union[None, Unset, str]
        if isinstance(self.figi, Unset):
            figi = UNSET
        else:
            figi = self.figi

        composite_figi: Union[None, Unset, str]
        if isinstance(self.composite_figi, Unset):
            composite_figi = UNSET
        else:
            composite_figi = self.composite_figi

        listings: Union[Unset, list[dict[str, Any]]] = UNSET
        if not isinstance(self.listings, Unset):
            listings = []
            for listings_item_data in self.listings:
                listings_item = listings_item_data.to_dict()
                listings.append(listings_item)



        homepage_url: Union[None, Unset, str]
        if isinstance(self.homepage_url, Unset):
            homepage_url = UNSET
        else:
            homepage_url = self.homepage_url

        homepage_source: Union[None, Unset, str]
        if isinstance(self.homepage_source, Unset):
            homepage_source = UNSET
        else:
            homepage_source = self.homepage_source

        logo: Union[None, Unset, dict[str, Any]]
        if isinstance(self.logo, Unset):
            logo = UNSET
        elif isinstance(self.logo, Logo):
            logo = self.logo.to_dict()
        else:
            logo = self.logo

        oics_code: Union[None, Unset, str]
        if isinstance(self.oics_code, Unset):
            oics_code = UNSET
        else:
            oics_code = self.oics_code

        oics_confidence: Union[None, Unset, float]
        if isinstance(self.oics_confidence, Unset):
            oics_confidence = UNSET
        else:
            oics_confidence = self.oics_confidence

        oics_method: Union[None, Unset, str]
        if isinstance(self.oics_method, Unset):
            oics_method = UNSET
        else:
            oics_method = self.oics_method

        oics_basis: Union[None, Unset, str]
        if isinstance(self.oics_basis, Unset):
            oics_basis = UNSET
        else:
            oics_basis = self.oics_basis


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "id": id,
            "slug": slug,
            "name": name,
            "legal_name": legal_name,
            "country_code": country_code,
            "country_name": country_name,
            "lei": lei,
            "cik": cik,
            "description": description,
            "listing_status": listing_status,
            "filings_count": filings_count,
            "filings_by_year": filings_by_year,
            "latest_annual_report_id": latest_annual_report_id,
        })
        if industry is not UNSET:
            field_dict["industry"] = industry
        if sources is not UNSET:
            field_dict["sources"] = sources
        if ticker is not UNSET:
            field_dict["ticker"] = ticker
        if mic is not UNSET:
            field_dict["mic"] = mic
        if isins is not UNSET:
            field_dict["isins"] = isins
        if figi is not UNSET:
            field_dict["figi"] = figi
        if composite_figi is not UNSET:
            field_dict["composite_figi"] = composite_figi
        if listings is not UNSET:
            field_dict["listings"] = listings
        if homepage_url is not UNSET:
            field_dict["homepage_url"] = homepage_url
        if homepage_source is not UNSET:
            field_dict["homepage_source"] = homepage_source
        if logo is not UNSET:
            field_dict["logo"] = logo
        if oics_code is not UNSET:
            field_dict["oics_code"] = oics_code
        if oics_confidence is not UNSET:
            field_dict["oics_confidence"] = oics_confidence
        if oics_method is not UNSET:
            field_dict["oics_method"] = oics_method
        if oics_basis is not UNSET:
            field_dict["oics_basis"] = oics_basis

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.company_filings_by_year import CompanyFilingsByYear
        from ..models.listing import Listing
        from ..models.company_source import CompanySource
        from ..models.logo import Logo
        from ..models.industry import Industry
        d = dict(src_dict)
        id = d.pop("id")

        slug = d.pop("slug")

        name = d.pop("name")

        def _parse_legal_name(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        legal_name = _parse_legal_name(d.pop("legal_name"))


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


        def _parse_cik(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        cik = _parse_cik(d.pop("cik"))


        def _parse_description(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        description = _parse_description(d.pop("description"))


        listing_status = d.pop("listing_status")

        filings_count = d.pop("filings_count")

        filings_by_year = CompanyFilingsByYear.from_dict(d.pop("filings_by_year"))




        def _parse_latest_annual_report_id(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        latest_annual_report_id = _parse_latest_annual_report_id(d.pop("latest_annual_report_id"))


        def _parse_industry(data: object) -> Union['Industry', None, Unset]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                industry_type_0 = Industry.from_dict(data)



                return industry_type_0
            except: # noqa: E722
                pass
            return cast(Union['Industry', None, Unset], data)

        industry = _parse_industry(d.pop("industry", UNSET))


        sources = []
        _sources = d.pop("sources", UNSET)
        for sources_item_data in (_sources or []):
            sources_item = CompanySource.from_dict(sources_item_data)



            sources.append(sources_item)


        def _parse_ticker(data: object) -> Union[None, Unset, str]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, str], data)

        ticker = _parse_ticker(d.pop("ticker", UNSET))


        def _parse_mic(data: object) -> Union[None, Unset, str]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, str], data)

        mic = _parse_mic(d.pop("mic", UNSET))


        isins = cast(list[str], d.pop("isins", UNSET))


        def _parse_figi(data: object) -> Union[None, Unset, str]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, str], data)

        figi = _parse_figi(d.pop("figi", UNSET))


        def _parse_composite_figi(data: object) -> Union[None, Unset, str]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, str], data)

        composite_figi = _parse_composite_figi(d.pop("composite_figi", UNSET))


        listings = []
        _listings = d.pop("listings", UNSET)
        for listings_item_data in (_listings or []):
            listings_item = Listing.from_dict(listings_item_data)



            listings.append(listings_item)


        def _parse_homepage_url(data: object) -> Union[None, Unset, str]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, str], data)

        homepage_url = _parse_homepage_url(d.pop("homepage_url", UNSET))


        def _parse_homepage_source(data: object) -> Union[None, Unset, str]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, str], data)

        homepage_source = _parse_homepage_source(d.pop("homepage_source", UNSET))


        def _parse_logo(data: object) -> Union['Logo', None, Unset]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                logo_type_0 = Logo.from_dict(data)



                return logo_type_0
            except: # noqa: E722
                pass
            return cast(Union['Logo', None, Unset], data)

        logo = _parse_logo(d.pop("logo", UNSET))


        def _parse_oics_code(data: object) -> Union[None, Unset, str]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, str], data)

        oics_code = _parse_oics_code(d.pop("oics_code", UNSET))


        def _parse_oics_confidence(data: object) -> Union[None, Unset, float]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, float], data)

        oics_confidence = _parse_oics_confidence(d.pop("oics_confidence", UNSET))


        def _parse_oics_method(data: object) -> Union[None, Unset, str]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, str], data)

        oics_method = _parse_oics_method(d.pop("oics_method", UNSET))


        def _parse_oics_basis(data: object) -> Union[None, Unset, str]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, str], data)

        oics_basis = _parse_oics_basis(d.pop("oics_basis", UNSET))


        company = cls(
            id=id,
            slug=slug,
            name=name,
            legal_name=legal_name,
            country_code=country_code,
            country_name=country_name,
            lei=lei,
            cik=cik,
            description=description,
            listing_status=listing_status,
            filings_count=filings_count,
            filings_by_year=filings_by_year,
            latest_annual_report_id=latest_annual_report_id,
            industry=industry,
            sources=sources,
            ticker=ticker,
            mic=mic,
            isins=isins,
            figi=figi,
            composite_figi=composite_figi,
            listings=listings,
            homepage_url=homepage_url,
            homepage_source=homepage_source,
            logo=logo,
            oics_code=oics_code,
            oics_confidence=oics_confidence,
            oics_method=oics_method,
            oics_basis=oics_basis,
        )


        company.additional_properties = d
        return company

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
