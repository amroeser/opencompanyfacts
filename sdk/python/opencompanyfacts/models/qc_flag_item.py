from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from typing import cast
from typing import cast, Union






T = TypeVar("T", bound="QCFlagItem")



@_attrs_define
class QCFlagItem:
    """ 
        Attributes:
            company_id (str):
            company_name (str):
            company_slug (str):
            line_item_code (str):
            line_item_name (str):
            fiscal_year (int):
            fiscal_period (str):
            value (float):
            currency (str):
            flags (list[str]):
            reasons (list[str]):
            source_filing_id (str):
            source_page (Union[None, int]):
     """

    company_id: str
    company_name: str
    company_slug: str
    line_item_code: str
    line_item_name: str
    fiscal_year: int
    fiscal_period: str
    value: float
    currency: str
    flags: list[str]
    reasons: list[str]
    source_filing_id: str
    source_page: Union[None, int]
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        company_id = self.company_id

        company_name = self.company_name

        company_slug = self.company_slug

        line_item_code = self.line_item_code

        line_item_name = self.line_item_name

        fiscal_year = self.fiscal_year

        fiscal_period = self.fiscal_period

        value = self.value

        currency = self.currency

        flags = self.flags



        reasons = self.reasons



        source_filing_id = self.source_filing_id

        source_page: Union[None, int]
        source_page = self.source_page


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "company_id": company_id,
            "company_name": company_name,
            "company_slug": company_slug,
            "line_item_code": line_item_code,
            "line_item_name": line_item_name,
            "fiscal_year": fiscal_year,
            "fiscal_period": fiscal_period,
            "value": value,
            "currency": currency,
            "flags": flags,
            "reasons": reasons,
            "source_filing_id": source_filing_id,
            "source_page": source_page,
        })

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        company_id = d.pop("company_id")

        company_name = d.pop("company_name")

        company_slug = d.pop("company_slug")

        line_item_code = d.pop("line_item_code")

        line_item_name = d.pop("line_item_name")

        fiscal_year = d.pop("fiscal_year")

        fiscal_period = d.pop("fiscal_period")

        value = d.pop("value")

        currency = d.pop("currency")

        flags = cast(list[str], d.pop("flags"))


        reasons = cast(list[str], d.pop("reasons"))


        source_filing_id = d.pop("source_filing_id")

        def _parse_source_page(data: object) -> Union[None, int]:
            if data is None:
                return data
            return cast(Union[None, int], data)

        source_page = _parse_source_page(d.pop("source_page"))


        qc_flag_item = cls(
            company_id=company_id,
            company_name=company_name,
            company_slug=company_slug,
            line_item_code=line_item_code,
            line_item_name=line_item_name,
            fiscal_year=fiscal_year,
            fiscal_period=fiscal_period,
            value=value,
            currency=currency,
            flags=flags,
            reasons=reasons,
            source_filing_id=source_filing_id,
            source_page=source_page,
        )


        qc_flag_item.additional_properties = d
        return qc_flag_item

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
