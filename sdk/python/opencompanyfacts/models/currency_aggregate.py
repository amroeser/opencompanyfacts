from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from typing import cast, Union






T = TypeVar("T", bound="CurrencyAggregate")



@_attrs_define
class CurrencyAggregate:
    """ 
        Attributes:
            currency (str):
            companies (int):
            revenue (Union[None, float]):
            net_income (Union[None, float]):
     """

    currency: str
    companies: int
    revenue: Union[None, float]
    net_income: Union[None, float]
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        currency = self.currency

        companies = self.companies

        revenue: Union[None, float]
        revenue = self.revenue

        net_income: Union[None, float]
        net_income = self.net_income


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "currency": currency,
            "companies": companies,
            "revenue": revenue,
            "net_income": net_income,
        })

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        currency = d.pop("currency")

        companies = d.pop("companies")

        def _parse_revenue(data: object) -> Union[None, float]:
            if data is None:
                return data
            return cast(Union[None, float], data)

        revenue = _parse_revenue(d.pop("revenue"))


        def _parse_net_income(data: object) -> Union[None, float]:
            if data is None:
                return data
            return cast(Union[None, float], data)

        net_income = _parse_net_income(d.pop("net_income"))


        currency_aggregate = cls(
            currency=currency,
            companies=companies,
            revenue=revenue,
            net_income=net_income,
        )


        currency_aggregate.additional_properties = d
        return currency_aggregate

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
