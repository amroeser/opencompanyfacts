from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from ..models.reverse_dcf_body_solve_for import ReverseDcfBodySolveFor
from ..types import UNSET, Unset
from typing import cast
from typing import cast, Union
from typing import Union

if TYPE_CHECKING:
  from ..models.dcf_overrides import DcfOverrides





T = TypeVar("T", bound="ReverseDcfBody")



@_attrs_define
class ReverseDcfBody:
    """ 
        Attributes:
            price (Union[None, Unset, float]): price per share in the company's reporting currency; omitted: the latest
                stored close (opt-in provider) is used
            market_cap (Union[None, Unset, float]): market capitalisation (when no share count is reported)
            solve_for (Union[Unset, ReverseDcfBodySolveFor]):  Default: ReverseDcfBodySolveFor.BOTH.
            overrides (Union[Unset, DcfOverrides]): Every field optional; omitted fields fall back to the company's history
                or public reference data.
     """

    price: Union[None, Unset, float] = UNSET
    market_cap: Union[None, Unset, float] = UNSET
    solve_for: Union[Unset, ReverseDcfBodySolveFor] = ReverseDcfBodySolveFor.BOTH
    overrides: Union[Unset, 'DcfOverrides'] = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        from ..models.dcf_overrides import DcfOverrides
        price: Union[None, Unset, float]
        if isinstance(self.price, Unset):
            price = UNSET
        else:
            price = self.price

        market_cap: Union[None, Unset, float]
        if isinstance(self.market_cap, Unset):
            market_cap = UNSET
        else:
            market_cap = self.market_cap

        solve_for: Union[Unset, str] = UNSET
        if not isinstance(self.solve_for, Unset):
            solve_for = self.solve_for.value


        overrides: Union[Unset, dict[str, Any]] = UNSET
        if not isinstance(self.overrides, Unset):
            overrides = self.overrides.to_dict()


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
        })
        if price is not UNSET:
            field_dict["price"] = price
        if market_cap is not UNSET:
            field_dict["market_cap"] = market_cap
        if solve_for is not UNSET:
            field_dict["solve_for"] = solve_for
        if overrides is not UNSET:
            field_dict["overrides"] = overrides

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.dcf_overrides import DcfOverrides
        d = dict(src_dict)
        def _parse_price(data: object) -> Union[None, Unset, float]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, float], data)

        price = _parse_price(d.pop("price", UNSET))


        def _parse_market_cap(data: object) -> Union[None, Unset, float]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, float], data)

        market_cap = _parse_market_cap(d.pop("market_cap", UNSET))


        _solve_for = d.pop("solve_for", UNSET)
        solve_for: Union[Unset, ReverseDcfBodySolveFor]
        if isinstance(_solve_for,  Unset):
            solve_for = UNSET
        else:
            solve_for = ReverseDcfBodySolveFor(_solve_for)




        _overrides = d.pop("overrides", UNSET)
        overrides: Union[Unset, DcfOverrides]
        if isinstance(_overrides,  Unset):
            overrides = UNSET
        else:
            overrides = DcfOverrides.from_dict(_overrides)




        reverse_dcf_body = cls(
            price=price,
            market_cap=market_cap,
            solve_for=solve_for,
            overrides=overrides,
        )


        reverse_dcf_body.additional_properties = d
        return reverse_dcf_body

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
