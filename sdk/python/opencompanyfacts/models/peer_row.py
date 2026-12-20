from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from typing import cast
from typing import cast, Union

if TYPE_CHECKING:
  from ..models.peer_row_values import PeerRowValues





T = TypeVar("T", bound="PeerRow")



@_attrs_define
class PeerRow:
    """ 
        Attributes:
            company_id (str):
            slug (str):
            name (str):
            country_code (Union[None, str]):
            industry (Union[None, str]):
            fiscal_year (Union[None, int]):
            currency (Union[None, str]):
            is_self (bool):
            values (PeerRowValues):
     """

    company_id: str
    slug: str
    name: str
    country_code: Union[None, str]
    industry: Union[None, str]
    fiscal_year: Union[None, int]
    currency: Union[None, str]
    is_self: bool
    values: 'PeerRowValues'
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        from ..models.peer_row_values import PeerRowValues
        company_id = self.company_id

        slug = self.slug

        name = self.name

        country_code: Union[None, str]
        country_code = self.country_code

        industry: Union[None, str]
        industry = self.industry

        fiscal_year: Union[None, int]
        fiscal_year = self.fiscal_year

        currency: Union[None, str]
        currency = self.currency

        is_self = self.is_self

        values = self.values.to_dict()


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "company_id": company_id,
            "slug": slug,
            "name": name,
            "country_code": country_code,
            "industry": industry,
            "fiscal_year": fiscal_year,
            "currency": currency,
            "is_self": is_self,
            "values": values,
        })

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.peer_row_values import PeerRowValues
        d = dict(src_dict)
        company_id = d.pop("company_id")

        slug = d.pop("slug")

        name = d.pop("name")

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


        is_self = d.pop("is_self")

        values = PeerRowValues.from_dict(d.pop("values"))




        peer_row = cls(
            company_id=company_id,
            slug=slug,
            name=name,
            country_code=country_code,
            industry=industry,
            fiscal_year=fiscal_year,
            currency=currency,
            is_self=is_self,
            values=values,
        )


        peer_row.additional_properties = d
        return peer_row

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
