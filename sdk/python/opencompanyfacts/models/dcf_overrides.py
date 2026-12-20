from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from ..models.dcf_overrides_terminal_method_type_0 import DcfOverridesTerminalMethodType0
from ..types import UNSET, Unset
from typing import cast, Union
from typing import Union






T = TypeVar("T", bound="DcfOverrides")



@_attrs_define
class DcfOverrides:
    """ Every field optional; omitted fields fall back to the company's history or public reference data.

        Attributes:
            base_year (Union[None, Unset, int]):
            years (Union[None, Unset, int]):
            growth_start (Union[None, Unset, float]):
            terminal_growth (Union[None, Unset, float]):
            margin_start (Union[None, Unset, float]):
            margin_target (Union[None, Unset, float]):
            tax_rate (Union[None, Unset, float]):
            capex_pct (Union[None, Unset, float]):
            da_pct (Union[None, Unset, float]):
            nwc_pct (Union[None, Unset, float]):
            wacc (Union[None, Unset, float]):
            risk_free (Union[None, Unset, float]):
            erp (Union[None, Unset, float]):
            unlevered_beta (Union[None, Unset, float]):
            industry (Union[None, Unset, str]):
            debt_to_equity (Union[None, Unset, float]):
            credit_spread (Union[None, Unset, float]):
            cost_of_debt (Union[None, Unset, float]):
            ronic (Union[None, Unset, float]):
            terminal_method (Union[DcfOverridesTerminalMethodType0, None, Unset]):
            exit_multiple (Union[None, Unset, float]):
            mid_year (Union[None, Unset, bool]):
            net_debt (Union[None, Unset, float]):
            include_pensions (Union[None, Unset, bool]):
            shares (Union[None, Unset, float]):
            price (Union[None, Unset, float]): price per share in the reporting currency; overrides the stored price
            use_market (Union[None, Unset, bool]): false: ignore stored prices (book-value weights, as before)
     """

    base_year: Union[None, Unset, int] = UNSET
    years: Union[None, Unset, int] = UNSET
    growth_start: Union[None, Unset, float] = UNSET
    terminal_growth: Union[None, Unset, float] = UNSET
    margin_start: Union[None, Unset, float] = UNSET
    margin_target: Union[None, Unset, float] = UNSET
    tax_rate: Union[None, Unset, float] = UNSET
    capex_pct: Union[None, Unset, float] = UNSET
    da_pct: Union[None, Unset, float] = UNSET
    nwc_pct: Union[None, Unset, float] = UNSET
    wacc: Union[None, Unset, float] = UNSET
    risk_free: Union[None, Unset, float] = UNSET
    erp: Union[None, Unset, float] = UNSET
    unlevered_beta: Union[None, Unset, float] = UNSET
    industry: Union[None, Unset, str] = UNSET
    debt_to_equity: Union[None, Unset, float] = UNSET
    credit_spread: Union[None, Unset, float] = UNSET
    cost_of_debt: Union[None, Unset, float] = UNSET
    ronic: Union[None, Unset, float] = UNSET
    terminal_method: Union[DcfOverridesTerminalMethodType0, None, Unset] = UNSET
    exit_multiple: Union[None, Unset, float] = UNSET
    mid_year: Union[None, Unset, bool] = UNSET
    net_debt: Union[None, Unset, float] = UNSET
    include_pensions: Union[None, Unset, bool] = UNSET
    shares: Union[None, Unset, float] = UNSET
    price: Union[None, Unset, float] = UNSET
    use_market: Union[None, Unset, bool] = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        base_year: Union[None, Unset, int]
        if isinstance(self.base_year, Unset):
            base_year = UNSET
        else:
            base_year = self.base_year

        years: Union[None, Unset, int]
        if isinstance(self.years, Unset):
            years = UNSET
        else:
            years = self.years

        growth_start: Union[None, Unset, float]
        if isinstance(self.growth_start, Unset):
            growth_start = UNSET
        else:
            growth_start = self.growth_start

        terminal_growth: Union[None, Unset, float]
        if isinstance(self.terminal_growth, Unset):
            terminal_growth = UNSET
        else:
            terminal_growth = self.terminal_growth

        margin_start: Union[None, Unset, float]
        if isinstance(self.margin_start, Unset):
            margin_start = UNSET
        else:
            margin_start = self.margin_start

        margin_target: Union[None, Unset, float]
        if isinstance(self.margin_target, Unset):
            margin_target = UNSET
        else:
            margin_target = self.margin_target

        tax_rate: Union[None, Unset, float]
        if isinstance(self.tax_rate, Unset):
            tax_rate = UNSET
        else:
            tax_rate = self.tax_rate

        capex_pct: Union[None, Unset, float]
        if isinstance(self.capex_pct, Unset):
            capex_pct = UNSET
        else:
            capex_pct = self.capex_pct

        da_pct: Union[None, Unset, float]
        if isinstance(self.da_pct, Unset):
            da_pct = UNSET
        else:
            da_pct = self.da_pct

        nwc_pct: Union[None, Unset, float]
        if isinstance(self.nwc_pct, Unset):
            nwc_pct = UNSET
        else:
            nwc_pct = self.nwc_pct

        wacc: Union[None, Unset, float]
        if isinstance(self.wacc, Unset):
            wacc = UNSET
        else:
            wacc = self.wacc

        risk_free: Union[None, Unset, float]
        if isinstance(self.risk_free, Unset):
            risk_free = UNSET
        else:
            risk_free = self.risk_free

        erp: Union[None, Unset, float]
        if isinstance(self.erp, Unset):
            erp = UNSET
        else:
            erp = self.erp

        unlevered_beta: Union[None, Unset, float]
        if isinstance(self.unlevered_beta, Unset):
            unlevered_beta = UNSET
        else:
            unlevered_beta = self.unlevered_beta

        industry: Union[None, Unset, str]
        if isinstance(self.industry, Unset):
            industry = UNSET
        else:
            industry = self.industry

        debt_to_equity: Union[None, Unset, float]
        if isinstance(self.debt_to_equity, Unset):
            debt_to_equity = UNSET
        else:
            debt_to_equity = self.debt_to_equity

        credit_spread: Union[None, Unset, float]
        if isinstance(self.credit_spread, Unset):
            credit_spread = UNSET
        else:
            credit_spread = self.credit_spread

        cost_of_debt: Union[None, Unset, float]
        if isinstance(self.cost_of_debt, Unset):
            cost_of_debt = UNSET
        else:
            cost_of_debt = self.cost_of_debt

        ronic: Union[None, Unset, float]
        if isinstance(self.ronic, Unset):
            ronic = UNSET
        else:
            ronic = self.ronic

        terminal_method: Union[None, Unset, str]
        if isinstance(self.terminal_method, Unset):
            terminal_method = UNSET
        elif isinstance(self.terminal_method, DcfOverridesTerminalMethodType0):
            terminal_method = self.terminal_method.value
        else:
            terminal_method = self.terminal_method

        exit_multiple: Union[None, Unset, float]
        if isinstance(self.exit_multiple, Unset):
            exit_multiple = UNSET
        else:
            exit_multiple = self.exit_multiple

        mid_year: Union[None, Unset, bool]
        if isinstance(self.mid_year, Unset):
            mid_year = UNSET
        else:
            mid_year = self.mid_year

        net_debt: Union[None, Unset, float]
        if isinstance(self.net_debt, Unset):
            net_debt = UNSET
        else:
            net_debt = self.net_debt

        include_pensions: Union[None, Unset, bool]
        if isinstance(self.include_pensions, Unset):
            include_pensions = UNSET
        else:
            include_pensions = self.include_pensions

        shares: Union[None, Unset, float]
        if isinstance(self.shares, Unset):
            shares = UNSET
        else:
            shares = self.shares

        price: Union[None, Unset, float]
        if isinstance(self.price, Unset):
            price = UNSET
        else:
            price = self.price

        use_market: Union[None, Unset, bool]
        if isinstance(self.use_market, Unset):
            use_market = UNSET
        else:
            use_market = self.use_market


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
        })
        if base_year is not UNSET:
            field_dict["base_year"] = base_year
        if years is not UNSET:
            field_dict["years"] = years
        if growth_start is not UNSET:
            field_dict["growth_start"] = growth_start
        if terminal_growth is not UNSET:
            field_dict["terminal_growth"] = terminal_growth
        if margin_start is not UNSET:
            field_dict["margin_start"] = margin_start
        if margin_target is not UNSET:
            field_dict["margin_target"] = margin_target
        if tax_rate is not UNSET:
            field_dict["tax_rate"] = tax_rate
        if capex_pct is not UNSET:
            field_dict["capex_pct"] = capex_pct
        if da_pct is not UNSET:
            field_dict["da_pct"] = da_pct
        if nwc_pct is not UNSET:
            field_dict["nwc_pct"] = nwc_pct
        if wacc is not UNSET:
            field_dict["wacc"] = wacc
        if risk_free is not UNSET:
            field_dict["risk_free"] = risk_free
        if erp is not UNSET:
            field_dict["erp"] = erp
        if unlevered_beta is not UNSET:
            field_dict["unlevered_beta"] = unlevered_beta
        if industry is not UNSET:
            field_dict["industry"] = industry
        if debt_to_equity is not UNSET:
            field_dict["debt_to_equity"] = debt_to_equity
        if credit_spread is not UNSET:
            field_dict["credit_spread"] = credit_spread
        if cost_of_debt is not UNSET:
            field_dict["cost_of_debt"] = cost_of_debt
        if ronic is not UNSET:
            field_dict["ronic"] = ronic
        if terminal_method is not UNSET:
            field_dict["terminal_method"] = terminal_method
        if exit_multiple is not UNSET:
            field_dict["exit_multiple"] = exit_multiple
        if mid_year is not UNSET:
            field_dict["mid_year"] = mid_year
        if net_debt is not UNSET:
            field_dict["net_debt"] = net_debt
        if include_pensions is not UNSET:
            field_dict["include_pensions"] = include_pensions
        if shares is not UNSET:
            field_dict["shares"] = shares
        if price is not UNSET:
            field_dict["price"] = price
        if use_market is not UNSET:
            field_dict["use_market"] = use_market

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        d = dict(src_dict)
        def _parse_base_year(data: object) -> Union[None, Unset, int]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, int], data)

        base_year = _parse_base_year(d.pop("base_year", UNSET))


        def _parse_years(data: object) -> Union[None, Unset, int]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, int], data)

        years = _parse_years(d.pop("years", UNSET))


        def _parse_growth_start(data: object) -> Union[None, Unset, float]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, float], data)

        growth_start = _parse_growth_start(d.pop("growth_start", UNSET))


        def _parse_terminal_growth(data: object) -> Union[None, Unset, float]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, float], data)

        terminal_growth = _parse_terminal_growth(d.pop("terminal_growth", UNSET))


        def _parse_margin_start(data: object) -> Union[None, Unset, float]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, float], data)

        margin_start = _parse_margin_start(d.pop("margin_start", UNSET))


        def _parse_margin_target(data: object) -> Union[None, Unset, float]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, float], data)

        margin_target = _parse_margin_target(d.pop("margin_target", UNSET))


        def _parse_tax_rate(data: object) -> Union[None, Unset, float]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, float], data)

        tax_rate = _parse_tax_rate(d.pop("tax_rate", UNSET))


        def _parse_capex_pct(data: object) -> Union[None, Unset, float]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, float], data)

        capex_pct = _parse_capex_pct(d.pop("capex_pct", UNSET))


        def _parse_da_pct(data: object) -> Union[None, Unset, float]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, float], data)

        da_pct = _parse_da_pct(d.pop("da_pct", UNSET))


        def _parse_nwc_pct(data: object) -> Union[None, Unset, float]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, float], data)

        nwc_pct = _parse_nwc_pct(d.pop("nwc_pct", UNSET))


        def _parse_wacc(data: object) -> Union[None, Unset, float]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, float], data)

        wacc = _parse_wacc(d.pop("wacc", UNSET))


        def _parse_risk_free(data: object) -> Union[None, Unset, float]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, float], data)

        risk_free = _parse_risk_free(d.pop("risk_free", UNSET))


        def _parse_erp(data: object) -> Union[None, Unset, float]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, float], data)

        erp = _parse_erp(d.pop("erp", UNSET))


        def _parse_unlevered_beta(data: object) -> Union[None, Unset, float]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, float], data)

        unlevered_beta = _parse_unlevered_beta(d.pop("unlevered_beta", UNSET))


        def _parse_industry(data: object) -> Union[None, Unset, str]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, str], data)

        industry = _parse_industry(d.pop("industry", UNSET))


        def _parse_debt_to_equity(data: object) -> Union[None, Unset, float]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, float], data)

        debt_to_equity = _parse_debt_to_equity(d.pop("debt_to_equity", UNSET))


        def _parse_credit_spread(data: object) -> Union[None, Unset, float]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, float], data)

        credit_spread = _parse_credit_spread(d.pop("credit_spread", UNSET))


        def _parse_cost_of_debt(data: object) -> Union[None, Unset, float]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, float], data)

        cost_of_debt = _parse_cost_of_debt(d.pop("cost_of_debt", UNSET))


        def _parse_ronic(data: object) -> Union[None, Unset, float]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, float], data)

        ronic = _parse_ronic(d.pop("ronic", UNSET))


        def _parse_terminal_method(data: object) -> Union[DcfOverridesTerminalMethodType0, None, Unset]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                terminal_method_type_0 = DcfOverridesTerminalMethodType0(data)



                return terminal_method_type_0
            except: # noqa: E722
                pass
            return cast(Union[DcfOverridesTerminalMethodType0, None, Unset], data)

        terminal_method = _parse_terminal_method(d.pop("terminal_method", UNSET))


        def _parse_exit_multiple(data: object) -> Union[None, Unset, float]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, float], data)

        exit_multiple = _parse_exit_multiple(d.pop("exit_multiple", UNSET))


        def _parse_mid_year(data: object) -> Union[None, Unset, bool]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, bool], data)

        mid_year = _parse_mid_year(d.pop("mid_year", UNSET))


        def _parse_net_debt(data: object) -> Union[None, Unset, float]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, float], data)

        net_debt = _parse_net_debt(d.pop("net_debt", UNSET))


        def _parse_include_pensions(data: object) -> Union[None, Unset, bool]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, bool], data)

        include_pensions = _parse_include_pensions(d.pop("include_pensions", UNSET))


        def _parse_shares(data: object) -> Union[None, Unset, float]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, float], data)

        shares = _parse_shares(d.pop("shares", UNSET))


        def _parse_price(data: object) -> Union[None, Unset, float]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, float], data)

        price = _parse_price(d.pop("price", UNSET))


        def _parse_use_market(data: object) -> Union[None, Unset, bool]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, bool], data)

        use_market = _parse_use_market(d.pop("use_market", UNSET))


        dcf_overrides = cls(
            base_year=base_year,
            years=years,
            growth_start=growth_start,
            terminal_growth=terminal_growth,
            margin_start=margin_start,
            margin_target=margin_target,
            tax_rate=tax_rate,
            capex_pct=capex_pct,
            da_pct=da_pct,
            nwc_pct=nwc_pct,
            wacc=wacc,
            risk_free=risk_free,
            erp=erp,
            unlevered_beta=unlevered_beta,
            industry=industry,
            debt_to_equity=debt_to_equity,
            credit_spread=credit_spread,
            cost_of_debt=cost_of_debt,
            ronic=ronic,
            terminal_method=terminal_method,
            exit_multiple=exit_multiple,
            mid_year=mid_year,
            net_debt=net_debt,
            include_pensions=include_pensions,
            shares=shares,
            price=price,
            use_market=use_market,
        )


        dcf_overrides.additional_properties = d
        return dcf_overrides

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
