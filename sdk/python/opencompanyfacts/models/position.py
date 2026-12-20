from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from ..types import UNSET, Unset
from typing import cast, Union
from typing import Union






T = TypeVar("T", bound="Position")



@_attrs_define
class Position:
    """ 
        Attributes:
            company (str): slug or id
            shares (float):
            buy_price (Union[None, Unset, float]):
            price (Union[None, Unset, float]): used only when no stored price exists
     """

    company: str
    shares: float
    buy_price: Union[None, Unset, float] = UNSET
    price: Union[None, Unset, float] = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        company = self.company

        shares = self.shares

        buy_price: Union[None, Unset, float]
        if isinstance(self.buy_price, Unset):
            buy_price = UNSET
        else:
            buy_price = self.buy_price

        price: Union[None, Unset, float]
        if isinstance(self.price, Unset):
            price = UNSET
        else:
            price = self.price


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
            "company": company,
            "shares": shares,
        })
        if buy_price is not UNSET:
            field_dict["buy_price"] = buy_price
        if price is not UNSET:
            field_dict["price"] = price

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        company = d.pop("company")

        shares = d.pop("shares")

        def _parse_buy_price(data: object) -> Union[None, Unset, float]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, float], data)

        buy_price = _parse_buy_price(d.pop("buy_price", UNSET))


        def _parse_price(data: object) -> Union[None, Unset, float]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, float], data)

        price = _parse_price(d.pop("price", UNSET))


        position = cls(
            company=company,
            shares=shares,
            buy_price=buy_price,
            price=price,
        )


        position.additional_properties = d
        return position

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
