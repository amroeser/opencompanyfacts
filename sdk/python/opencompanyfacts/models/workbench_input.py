from collections.abc import Mapping
from typing import Any, TypeVar, Optional, BinaryIO, TextIO, TYPE_CHECKING

from attrs import define as _attrs_define
from attrs import field as _attrs_field

from ..types import UNSET, Unset

from ..models.workbench_input_beta_source_type_0 import WorkbenchInputBetaSourceType0
from ..models.workbench_input_multiple_method_type_0 import WorkbenchInputMultipleMethodType0
from ..types import UNSET, Unset
from dateutil.parser import isoparse
from typing import cast
from typing import cast, Union
from typing import Union
import datetime

if TYPE_CHECKING:
  from ..models.workbench_input_net_debt_include_type_0 import WorkbenchInputNetDebtIncludeType0
  from ..models.segment import Segment
  from ..models.workbench_input_drivers_type_0 import WorkbenchInputDriversType0





T = TypeVar("T", bound="WorkbenchInput")



@_attrs_define
class WorkbenchInput:
    """ All fields optional; omitted fields come from the company's history or public reference data (shown with their
    basis).

        Attributes:
            valuation_date (Union[None, Unset, datetime.date]):
            base_year (Union[None, Unset, int]):
            years (Union[None, Unset, int]):
            terminal_growth (Union[None, Unset, float]):
            terminal_growth_rationale (Union[None, Unset, str]):
            drivers (Union['WorkbenchInputDriversType0', None, Unset]): Forecast drivers, e.g. {'ebitda_margin': 0.18,
                'dso': 55}
            risk_free (Union[None, Unset, float]):
            mrp (Union[None, Unset, float]):
            beta (Union[None, Unset, float]):
            beta_source (Union[None, Unset, WorkbenchInputBetaSourceType0]):
            target_de (Union[None, Unset, float]):
            cost_of_debt (Union[None, Unset, float]):
            credit_spread (Union[None, Unset, float]):
            wacc_path (Union[None, Unset, list[float]]):
            net_debt_include (Union['WorkbenchInputNetDebtIncludeType0', None, Unset]):
            non_operating_assets (Union[None, Unset, float]):
            shares (Union[None, Unset, float]):
            multiple_method (Union[None, Unset, WorkbenchInputMultipleMethodType0]):
            add_peers (Union[None, Unset, list[str]]):
            remove_peers (Union[None, Unset, list[str]]):
            peer_limit (Union[None, Unset, int]):
            base_rate (Union[None, Unset, float]):
            idw_mrp (Union[None, Unset, float]):
            personal_taxes (Union[None, Unset, bool]):
            growth_deduction (Union[None, Unset, float]):
            payout_terminal (Union[None, Unset, float]):
            liquidation_value (Union[None, Unset, float]):
            legal_compensation (Union[None, Unset, bool]): Apply the 3-month average market price as a floor (squeeze-out
                style cases)
            segments (Union[None, Unset, list['Segment']]):
            holding_discount (Union[None, Unset, float]):
            chosen_low (Union[None, Unset, float]):
            chosen_high (Union[None, Unset, float]):
            rationale (Union[None, Unset, str]):
     """

    valuation_date: Union[None, Unset, datetime.date] = UNSET
    base_year: Union[None, Unset, int] = UNSET
    years: Union[None, Unset, int] = UNSET
    terminal_growth: Union[None, Unset, float] = UNSET
    terminal_growth_rationale: Union[None, Unset, str] = UNSET
    drivers: Union['WorkbenchInputDriversType0', None, Unset] = UNSET
    risk_free: Union[None, Unset, float] = UNSET
    mrp: Union[None, Unset, float] = UNSET
    beta: Union[None, Unset, float] = UNSET
    beta_source: Union[None, Unset, WorkbenchInputBetaSourceType0] = UNSET
    target_de: Union[None, Unset, float] = UNSET
    cost_of_debt: Union[None, Unset, float] = UNSET
    credit_spread: Union[None, Unset, float] = UNSET
    wacc_path: Union[None, Unset, list[float]] = UNSET
    net_debt_include: Union['WorkbenchInputNetDebtIncludeType0', None, Unset] = UNSET
    non_operating_assets: Union[None, Unset, float] = UNSET
    shares: Union[None, Unset, float] = UNSET
    multiple_method: Union[None, Unset, WorkbenchInputMultipleMethodType0] = UNSET
    add_peers: Union[None, Unset, list[str]] = UNSET
    remove_peers: Union[None, Unset, list[str]] = UNSET
    peer_limit: Union[None, Unset, int] = UNSET
    base_rate: Union[None, Unset, float] = UNSET
    idw_mrp: Union[None, Unset, float] = UNSET
    personal_taxes: Union[None, Unset, bool] = UNSET
    growth_deduction: Union[None, Unset, float] = UNSET
    payout_terminal: Union[None, Unset, float] = UNSET
    liquidation_value: Union[None, Unset, float] = UNSET
    legal_compensation: Union[None, Unset, bool] = UNSET
    segments: Union[None, Unset, list['Segment']] = UNSET
    holding_discount: Union[None, Unset, float] = UNSET
    chosen_low: Union[None, Unset, float] = UNSET
    chosen_high: Union[None, Unset, float] = UNSET
    rationale: Union[None, Unset, str] = UNSET
    additional_properties: dict[str, Any] = _attrs_field(init=False, factory=dict)


    def to_dict(self) -> dict[str, Any]:
        from ..models.workbench_input_net_debt_include_type_0 import WorkbenchInputNetDebtIncludeType0
        from ..models.segment import Segment
        from ..models.workbench_input_drivers_type_0 import WorkbenchInputDriversType0
        valuation_date: Union[None, Unset, str]
        if isinstance(self.valuation_date, Unset):
            valuation_date = UNSET
        elif isinstance(self.valuation_date, datetime.date):
            valuation_date = self.valuation_date.isoformat()
        else:
            valuation_date = self.valuation_date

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

        terminal_growth: Union[None, Unset, float]
        if isinstance(self.terminal_growth, Unset):
            terminal_growth = UNSET
        else:
            terminal_growth = self.terminal_growth

        terminal_growth_rationale: Union[None, Unset, str]
        if isinstance(self.terminal_growth_rationale, Unset):
            terminal_growth_rationale = UNSET
        else:
            terminal_growth_rationale = self.terminal_growth_rationale

        drivers: Union[None, Unset, dict[str, Any]]
        if isinstance(self.drivers, Unset):
            drivers = UNSET
        elif isinstance(self.drivers, WorkbenchInputDriversType0):
            drivers = self.drivers.to_dict()
        else:
            drivers = self.drivers

        risk_free: Union[None, Unset, float]
        if isinstance(self.risk_free, Unset):
            risk_free = UNSET
        else:
            risk_free = self.risk_free

        mrp: Union[None, Unset, float]
        if isinstance(self.mrp, Unset):
            mrp = UNSET
        else:
            mrp = self.mrp

        beta: Union[None, Unset, float]
        if isinstance(self.beta, Unset):
            beta = UNSET
        else:
            beta = self.beta

        beta_source: Union[None, Unset, str]
        if isinstance(self.beta_source, Unset):
            beta_source = UNSET
        elif isinstance(self.beta_source, WorkbenchInputBetaSourceType0):
            beta_source = self.beta_source.value
        else:
            beta_source = self.beta_source

        target_de: Union[None, Unset, float]
        if isinstance(self.target_de, Unset):
            target_de = UNSET
        else:
            target_de = self.target_de

        cost_of_debt: Union[None, Unset, float]
        if isinstance(self.cost_of_debt, Unset):
            cost_of_debt = UNSET
        else:
            cost_of_debt = self.cost_of_debt

        credit_spread: Union[None, Unset, float]
        if isinstance(self.credit_spread, Unset):
            credit_spread = UNSET
        else:
            credit_spread = self.credit_spread

        wacc_path: Union[None, Unset, list[float]]
        if isinstance(self.wacc_path, Unset):
            wacc_path = UNSET
        elif isinstance(self.wacc_path, list):
            wacc_path = self.wacc_path


        else:
            wacc_path = self.wacc_path

        net_debt_include: Union[None, Unset, dict[str, Any]]
        if isinstance(self.net_debt_include, Unset):
            net_debt_include = UNSET
        elif isinstance(self.net_debt_include, WorkbenchInputNetDebtIncludeType0):
            net_debt_include = self.net_debt_include.to_dict()
        else:
            net_debt_include = self.net_debt_include

        non_operating_assets: Union[None, Unset, float]
        if isinstance(self.non_operating_assets, Unset):
            non_operating_assets = UNSET
        else:
            non_operating_assets = self.non_operating_assets

        shares: Union[None, Unset, float]
        if isinstance(self.shares, Unset):
            shares = UNSET
        else:
            shares = self.shares

        multiple_method: Union[None, Unset, str]
        if isinstance(self.multiple_method, Unset):
            multiple_method = UNSET
        elif isinstance(self.multiple_method, WorkbenchInputMultipleMethodType0):
            multiple_method = self.multiple_method.value
        else:
            multiple_method = self.multiple_method

        add_peers: Union[None, Unset, list[str]]
        if isinstance(self.add_peers, Unset):
            add_peers = UNSET
        elif isinstance(self.add_peers, list):
            add_peers = self.add_peers


        else:
            add_peers = self.add_peers

        remove_peers: Union[None, Unset, list[str]]
        if isinstance(self.remove_peers, Unset):
            remove_peers = UNSET
        elif isinstance(self.remove_peers, list):
            remove_peers = self.remove_peers


        else:
            remove_peers = self.remove_peers

        peer_limit: Union[None, Unset, int]
        if isinstance(self.peer_limit, Unset):
            peer_limit = UNSET
        else:
            peer_limit = self.peer_limit

        base_rate: Union[None, Unset, float]
        if isinstance(self.base_rate, Unset):
            base_rate = UNSET
        else:
            base_rate = self.base_rate

        idw_mrp: Union[None, Unset, float]
        if isinstance(self.idw_mrp, Unset):
            idw_mrp = UNSET
        else:
            idw_mrp = self.idw_mrp

        personal_taxes: Union[None, Unset, bool]
        if isinstance(self.personal_taxes, Unset):
            personal_taxes = UNSET
        else:
            personal_taxes = self.personal_taxes

        growth_deduction: Union[None, Unset, float]
        if isinstance(self.growth_deduction, Unset):
            growth_deduction = UNSET
        else:
            growth_deduction = self.growth_deduction

        payout_terminal: Union[None, Unset, float]
        if isinstance(self.payout_terminal, Unset):
            payout_terminal = UNSET
        else:
            payout_terminal = self.payout_terminal

        liquidation_value: Union[None, Unset, float]
        if isinstance(self.liquidation_value, Unset):
            liquidation_value = UNSET
        else:
            liquidation_value = self.liquidation_value

        legal_compensation: Union[None, Unset, bool]
        if isinstance(self.legal_compensation, Unset):
            legal_compensation = UNSET
        else:
            legal_compensation = self.legal_compensation

        segments: Union[None, Unset, list[dict[str, Any]]]
        if isinstance(self.segments, Unset):
            segments = UNSET
        elif isinstance(self.segments, list):
            segments = []
            for segments_type_0_item_data in self.segments:
                segments_type_0_item = segments_type_0_item_data.to_dict()
                segments.append(segments_type_0_item)


        else:
            segments = self.segments

        holding_discount: Union[None, Unset, float]
        if isinstance(self.holding_discount, Unset):
            holding_discount = UNSET
        else:
            holding_discount = self.holding_discount

        chosen_low: Union[None, Unset, float]
        if isinstance(self.chosen_low, Unset):
            chosen_low = UNSET
        else:
            chosen_low = self.chosen_low

        chosen_high: Union[None, Unset, float]
        if isinstance(self.chosen_high, Unset):
            chosen_high = UNSET
        else:
            chosen_high = self.chosen_high

        rationale: Union[None, Unset, str]
        if isinstance(self.rationale, Unset):
            rationale = UNSET
        else:
            rationale = self.rationale


        field_dict: dict[str, Any] = {}
        field_dict.update(self.additional_properties)
        field_dict.update({
        })
        if valuation_date is not UNSET:
            field_dict["valuation_date"] = valuation_date
        if base_year is not UNSET:
            field_dict["base_year"] = base_year
        if years is not UNSET:
            field_dict["years"] = years
        if terminal_growth is not UNSET:
            field_dict["terminal_growth"] = terminal_growth
        if terminal_growth_rationale is not UNSET:
            field_dict["terminal_growth_rationale"] = terminal_growth_rationale
        if drivers is not UNSET:
            field_dict["drivers"] = drivers
        if risk_free is not UNSET:
            field_dict["risk_free"] = risk_free
        if mrp is not UNSET:
            field_dict["mrp"] = mrp
        if beta is not UNSET:
            field_dict["beta"] = beta
        if beta_source is not UNSET:
            field_dict["beta_source"] = beta_source
        if target_de is not UNSET:
            field_dict["target_de"] = target_de
        if cost_of_debt is not UNSET:
            field_dict["cost_of_debt"] = cost_of_debt
        if credit_spread is not UNSET:
            field_dict["credit_spread"] = credit_spread
        if wacc_path is not UNSET:
            field_dict["wacc_path"] = wacc_path
        if net_debt_include is not UNSET:
            field_dict["net_debt_include"] = net_debt_include
        if non_operating_assets is not UNSET:
            field_dict["non_operating_assets"] = non_operating_assets
        if shares is not UNSET:
            field_dict["shares"] = shares
        if multiple_method is not UNSET:
            field_dict["multiple_method"] = multiple_method
        if add_peers is not UNSET:
            field_dict["add_peers"] = add_peers
        if remove_peers is not UNSET:
            field_dict["remove_peers"] = remove_peers
        if peer_limit is not UNSET:
            field_dict["peer_limit"] = peer_limit
        if base_rate is not UNSET:
            field_dict["base_rate"] = base_rate
        if idw_mrp is not UNSET:
            field_dict["idw_mrp"] = idw_mrp
        if personal_taxes is not UNSET:
            field_dict["personal_taxes"] = personal_taxes
        if growth_deduction is not UNSET:
            field_dict["growth_deduction"] = growth_deduction
        if payout_terminal is not UNSET:
            field_dict["payout_terminal"] = payout_terminal
        if liquidation_value is not UNSET:
            field_dict["liquidation_value"] = liquidation_value
        if legal_compensation is not UNSET:
            field_dict["legal_compensation"] = legal_compensation
        if segments is not UNSET:
            field_dict["segments"] = segments
        if holding_discount is not UNSET:
            field_dict["holding_discount"] = holding_discount
        if chosen_low is not UNSET:
            field_dict["chosen_low"] = chosen_low
        if chosen_high is not UNSET:
            field_dict["chosen_high"] = chosen_high
        if rationale is not UNSET:
            field_dict["rationale"] = rationale

        return field_dict



    @classmethod
    def from_dict(cls: type[T], src_dict: Mapping[str, Any]) -> T:
        from ..models.workbench_input_net_debt_include_type_0 import WorkbenchInputNetDebtIncludeType0
        from ..models.segment import Segment
        from ..models.workbench_input_drivers_type_0 import WorkbenchInputDriversType0
        d = dict(src_dict)
        def _parse_valuation_date(data: object) -> Union[None, Unset, datetime.date]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                valuation_date_type_0 = isoparse(data).date()



                return valuation_date_type_0
            except: # noqa: E722
                pass
            return cast(Union[None, Unset, datetime.date], data)

        valuation_date = _parse_valuation_date(d.pop("valuation_date", UNSET))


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


        def _parse_terminal_growth(data: object) -> Union[None, Unset, float]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, float], data)

        terminal_growth = _parse_terminal_growth(d.pop("terminal_growth", UNSET))


        def _parse_terminal_growth_rationale(data: object) -> Union[None, Unset, str]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, str], data)

        terminal_growth_rationale = _parse_terminal_growth_rationale(d.pop("terminal_growth_rationale", UNSET))


        def _parse_drivers(data: object) -> Union['WorkbenchInputDriversType0', None, Unset]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                drivers_type_0 = WorkbenchInputDriversType0.from_dict(data)



                return drivers_type_0
            except: # noqa: E722
                pass
            return cast(Union['WorkbenchInputDriversType0', None, Unset], data)

        drivers = _parse_drivers(d.pop("drivers", UNSET))


        def _parse_risk_free(data: object) -> Union[None, Unset, float]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, float], data)

        risk_free = _parse_risk_free(d.pop("risk_free", UNSET))


        def _parse_mrp(data: object) -> Union[None, Unset, float]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, float], data)

        mrp = _parse_mrp(d.pop("mrp", UNSET))


        def _parse_beta(data: object) -> Union[None, Unset, float]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, float], data)

        beta = _parse_beta(d.pop("beta", UNSET))


        def _parse_beta_source(data: object) -> Union[None, Unset, WorkbenchInputBetaSourceType0]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                beta_source_type_0 = WorkbenchInputBetaSourceType0(data)



                return beta_source_type_0
            except: # noqa: E722
                pass
            return cast(Union[None, Unset, WorkbenchInputBetaSourceType0], data)

        beta_source = _parse_beta_source(d.pop("beta_source", UNSET))


        def _parse_target_de(data: object) -> Union[None, Unset, float]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, float], data)

        target_de = _parse_target_de(d.pop("target_de", UNSET))


        def _parse_cost_of_debt(data: object) -> Union[None, Unset, float]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, float], data)

        cost_of_debt = _parse_cost_of_debt(d.pop("cost_of_debt", UNSET))


        def _parse_credit_spread(data: object) -> Union[None, Unset, float]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, float], data)

        credit_spread = _parse_credit_spread(d.pop("credit_spread", UNSET))


        def _parse_wacc_path(data: object) -> Union[None, Unset, list[float]]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, list):
                    raise TypeError()
                wacc_path_type_0 = cast(list[float], data)

                return wacc_path_type_0
            except: # noqa: E722
                pass
            return cast(Union[None, Unset, list[float]], data)

        wacc_path = _parse_wacc_path(d.pop("wacc_path", UNSET))


        def _parse_net_debt_include(data: object) -> Union['WorkbenchInputNetDebtIncludeType0', None, Unset]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, dict):
                    raise TypeError()
                net_debt_include_type_0 = WorkbenchInputNetDebtIncludeType0.from_dict(data)



                return net_debt_include_type_0
            except: # noqa: E722
                pass
            return cast(Union['WorkbenchInputNetDebtIncludeType0', None, Unset], data)

        net_debt_include = _parse_net_debt_include(d.pop("net_debt_include", UNSET))


        def _parse_non_operating_assets(data: object) -> Union[None, Unset, float]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, float], data)

        non_operating_assets = _parse_non_operating_assets(d.pop("non_operating_assets", UNSET))


        def _parse_shares(data: object) -> Union[None, Unset, float]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, float], data)

        shares = _parse_shares(d.pop("shares", UNSET))


        def _parse_multiple_method(data: object) -> Union[None, Unset, WorkbenchInputMultipleMethodType0]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, str):
                    raise TypeError()
                multiple_method_type_0 = WorkbenchInputMultipleMethodType0(data)



                return multiple_method_type_0
            except: # noqa: E722
                pass
            return cast(Union[None, Unset, WorkbenchInputMultipleMethodType0], data)

        multiple_method = _parse_multiple_method(d.pop("multiple_method", UNSET))


        def _parse_add_peers(data: object) -> Union[None, Unset, list[str]]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, list):
                    raise TypeError()
                add_peers_type_0 = cast(list[str], data)

                return add_peers_type_0
            except: # noqa: E722
                pass
            return cast(Union[None, Unset, list[str]], data)

        add_peers = _parse_add_peers(d.pop("add_peers", UNSET))


        def _parse_remove_peers(data: object) -> Union[None, Unset, list[str]]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, list):
                    raise TypeError()
                remove_peers_type_0 = cast(list[str], data)

                return remove_peers_type_0
            except: # noqa: E722
                pass
            return cast(Union[None, Unset, list[str]], data)

        remove_peers = _parse_remove_peers(d.pop("remove_peers", UNSET))


        def _parse_peer_limit(data: object) -> Union[None, Unset, int]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, int], data)

        peer_limit = _parse_peer_limit(d.pop("peer_limit", UNSET))


        def _parse_base_rate(data: object) -> Union[None, Unset, float]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, float], data)

        base_rate = _parse_base_rate(d.pop("base_rate", UNSET))


        def _parse_idw_mrp(data: object) -> Union[None, Unset, float]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, float], data)

        idw_mrp = _parse_idw_mrp(d.pop("idw_mrp", UNSET))


        def _parse_personal_taxes(data: object) -> Union[None, Unset, bool]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, bool], data)

        personal_taxes = _parse_personal_taxes(d.pop("personal_taxes", UNSET))


        def _parse_growth_deduction(data: object) -> Union[None, Unset, float]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, float], data)

        growth_deduction = _parse_growth_deduction(d.pop("growth_deduction", UNSET))


        def _parse_payout_terminal(data: object) -> Union[None, Unset, float]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, float], data)

        payout_terminal = _parse_payout_terminal(d.pop("payout_terminal", UNSET))


        def _parse_liquidation_value(data: object) -> Union[None, Unset, float]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, float], data)

        liquidation_value = _parse_liquidation_value(d.pop("liquidation_value", UNSET))


        def _parse_legal_compensation(data: object) -> Union[None, Unset, bool]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, bool], data)

        legal_compensation = _parse_legal_compensation(d.pop("legal_compensation", UNSET))


        def _parse_segments(data: object) -> Union[None, Unset, list['Segment']]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            try:
                if not isinstance(data, list):
                    raise TypeError()
                segments_type_0 = []
                _segments_type_0 = data
                for segments_type_0_item_data in (_segments_type_0):
                    segments_type_0_item = Segment.from_dict(segments_type_0_item_data)



                    segments_type_0.append(segments_type_0_item)

                return segments_type_0
            except: # noqa: E722
                pass
            return cast(Union[None, Unset, list['Segment']], data)

        segments = _parse_segments(d.pop("segments", UNSET))


        def _parse_holding_discount(data: object) -> Union[None, Unset, float]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, float], data)

        holding_discount = _parse_holding_discount(d.pop("holding_discount", UNSET))


        def _parse_chosen_low(data: object) -> Union[None, Unset, float]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, float], data)

        chosen_low = _parse_chosen_low(d.pop("chosen_low", UNSET))


        def _parse_chosen_high(data: object) -> Union[None, Unset, float]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, float], data)

        chosen_high = _parse_chosen_high(d.pop("chosen_high", UNSET))


        def _parse_rationale(data: object) -> Union[None, Unset, str]:
            if data is None:
                return data
            if isinstance(data, Unset):
                return data
            return cast(Union[None, Unset, str], data)

        rationale = _parse_rationale(d.pop("rationale", UNSET))


        workbench_input = cls(
            valuation_date=valuation_date,
            base_year=base_year,
            years=years,
            terminal_growth=terminal_growth,
            terminal_growth_rationale=terminal_growth_rationale,
            drivers=drivers,
            risk_free=risk_free,
            mrp=mrp,
            beta=beta,
            beta_source=beta_source,
            target_de=target_de,
            cost_of_debt=cost_of_debt,
            credit_spread=credit_spread,
            wacc_path=wacc_path,
            net_debt_include=net_debt_include,
            non_operating_assets=non_operating_assets,
            shares=shares,
            multiple_method=multiple_method,
            add_peers=add_peers,
            remove_peers=remove_peers,
            peer_limit=peer_limit,
            base_rate=base_rate,
            idw_mrp=idw_mrp,
            personal_taxes=personal_taxes,
            growth_deduction=growth_deduction,
            payout_terminal=payout_terminal,
            liquidation_value=liquidation_value,
            legal_compensation=legal_compensation,
            segments=segments,
            holding_discount=holding_discount,
            chosen_low=chosen_low,
            chosen_high=chosen_high,
            rationale=rationale,
        )


        workbench_input.additional_properties = d
        return workbench_input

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
