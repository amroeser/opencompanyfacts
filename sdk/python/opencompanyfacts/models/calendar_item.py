from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from typing import cast
from typing import cast, Union

if TYPE_CHECKING:
  from ..models.calendar_item_basis import CalendarItemBasis





T = TypeVar("T", bound="CalendarItem")



@_attrs_define
class CalendarItem:
    """ 
        Attributes:
            company_id (str):
            company_slug (str):
            company_name (str):
            country_code (Union[None, str]):
            report_kind (str):
            period_end (str):
            expected_date (str):
            window_start (Union[None, str]):
            window_end (Union[None, str]):
            legal_deadline (Union[None, str]):
            method (str):
            basis (CalendarItemBasis):
     """

    company_id: str
    company_slug: str
    company_name: str
    country_code: Union[None, str]
    report_kind: str
    period_end: str
    expected_date: str
    window_start: Union[None, str]
    window_end: Union[None, str]
    legal_deadline: Union[None, str]
    method: str
    basis: 'CalendarItemBasis'
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        from ..models.calendar_item_basis import CalendarItemBasis
        company_id = self.company_id

        company_slug = self.company_slug

        company_name = self.company_name

        country_code: Union[None, str]
        country_code = self.country_code

        report_kind = self.report_kind

        period_end = self.period_end

        expected_date = self.expected_date

        window_start: Union[None, str]
        window_start = self.window_start

        window_end: Union[None, str]
        window_end = self.window_end

        legal_deadline: Union[None, str]
        legal_deadline = self.legal_deadline

        method = self.method

        basis = self.basis.to_dict()


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "company_id": company_id,
            "company_slug": company_slug,
            "company_name": company_name,
            "country_code": country_code,
            "report_kind": report_kind,
            "period_end": period_end,
            "expected_date": expected_date,
            "window_start": window_start,
            "window_end": window_end,
            "legal_deadline": legal_deadline,
            "method": method,
            "basis": basis,
        })

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.calendar_item_basis import CalendarItemBasis
        d = dict(src_dict)
        company_id = d.pop("company_id")

        company_slug = d.pop("company_slug")

        company_name = d.pop("company_name")

        def _parse_country_code(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        country_code = _parse_country_code(d.pop("country_code"))


        report_kind = d.pop("report_kind")

        period_end = d.pop("period_end")

        expected_date = d.pop("expected_date")

        def _parse_window_start(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        window_start = _parse_window_start(d.pop("window_start"))


        def _parse_window_end(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        window_end = _parse_window_end(d.pop("window_end"))


        def _parse_legal_deadline(data: object) -> Union[None, str]:
            if data is None:
                return data
            return cast(Union[None, str], data)

        legal_deadline = _parse_legal_deadline(d.pop("legal_deadline"))


        method = d.pop("method")

        basis = CalendarItemBasis.from_dict(d.pop("basis"))




        calendar_item = cls(
            company_id=company_id,
            company_slug=company_slug,
            company_name=company_name,
            country_code=country_code,
            report_kind=report_kind,
            period_end=period_end,
            expected_date=expected_date,
            window_start=window_start,
            window_end=window_end,
            legal_deadline=legal_deadline,
            method=method,
            basis=basis,
        )


        calendar_item.additional_properties = d
        return calendar_item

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
