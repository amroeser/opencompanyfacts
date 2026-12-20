from http import HTTPStatus
from typing import Any, Optional, Union, cast

import httpx

from ...client import AuthenticatedClient, Client
from ...types import Response, UNSET
from ... import errors

from ...models.dcf_get_v1_companies_key_analysis_dcf_get_terminal_method_type_0 import DcfGetV1CompaniesKeyAnalysisDcfGetTerminalMethodType0
from ...models.problem import Problem
from ...types import UNSET, Unset
from typing import cast
from typing import cast, Union
from typing import Union



def _get_kwargs(
    key: str,
    *,
    years: Union[None, Unset, int] = UNSET,
    growth_start: Union[None, Unset, float] = UNSET,
    terminal_growth: Union[None, Unset, float] = UNSET,
    margin_start: Union[None, Unset, float] = UNSET,
    margin_target: Union[None, Unset, float] = UNSET,
    tax_rate: Union[None, Unset, float] = UNSET,
    capex_pct: Union[None, Unset, float] = UNSET,
    da_pct: Union[None, Unset, float] = UNSET,
    nwc_pct: Union[None, Unset, float] = UNSET,
    wacc: Union[None, Unset, float] = UNSET,
    risk_free: Union[None, Unset, float] = UNSET,
    erp: Union[None, Unset, float] = UNSET,
    unlevered_beta: Union[None, Unset, float] = UNSET,
    industry: Union[None, Unset, str] = UNSET,
    debt_to_equity: Union[None, Unset, float] = UNSET,
    credit_spread: Union[None, Unset, float] = UNSET,
    cost_of_debt: Union[None, Unset, float] = UNSET,
    ronic: Union[None, Unset, float] = UNSET,
    terminal_method: Union[DcfGetV1CompaniesKeyAnalysisDcfGetTerminalMethodType0, None, Unset] = UNSET,
    exit_multiple: Union[None, Unset, float] = UNSET,
    mid_year: Union[None, Unset, bool] = UNSET,
    net_debt: Union[None, Unset, float] = UNSET,
    include_pensions: Union[None, Unset, bool] = UNSET,
    shares: Union[None, Unset, float] = UNSET,
    base_year: Union[None, Unset, int] = UNSET,
    price: Union[None, Unset, float] = UNSET,
    use_market: Union[None, Unset, bool] = UNSET,

) -> dict[str, Any]:
    

    

    params: dict[str, Any] = {}

    json_years: Union[None, Unset, int]
    if isinstance(years, Unset):
        json_years = UNSET
    else:
        json_years = years
    params["years"] = json_years

    json_growth_start: Union[None, Unset, float]
    if isinstance(growth_start, Unset):
        json_growth_start = UNSET
    else:
        json_growth_start = growth_start
    params["growth_start"] = json_growth_start

    json_terminal_growth: Union[None, Unset, float]
    if isinstance(terminal_growth, Unset):
        json_terminal_growth = UNSET
    else:
        json_terminal_growth = terminal_growth
    params["terminal_growth"] = json_terminal_growth

    json_margin_start: Union[None, Unset, float]
    if isinstance(margin_start, Unset):
        json_margin_start = UNSET
    else:
        json_margin_start = margin_start
    params["margin_start"] = json_margin_start

    json_margin_target: Union[None, Unset, float]
    if isinstance(margin_target, Unset):
        json_margin_target = UNSET
    else:
        json_margin_target = margin_target
    params["margin_target"] = json_margin_target

    json_tax_rate: Union[None, Unset, float]
    if isinstance(tax_rate, Unset):
        json_tax_rate = UNSET
    else:
        json_tax_rate = tax_rate
    params["tax_rate"] = json_tax_rate

    json_capex_pct: Union[None, Unset, float]
    if isinstance(capex_pct, Unset):
        json_capex_pct = UNSET
    else:
        json_capex_pct = capex_pct
    params["capex_pct"] = json_capex_pct

    json_da_pct: Union[None, Unset, float]
    if isinstance(da_pct, Unset):
        json_da_pct = UNSET
    else:
        json_da_pct = da_pct
    params["da_pct"] = json_da_pct

    json_nwc_pct: Union[None, Unset, float]
    if isinstance(nwc_pct, Unset):
        json_nwc_pct = UNSET
    else:
        json_nwc_pct = nwc_pct
    params["nwc_pct"] = json_nwc_pct

    json_wacc: Union[None, Unset, float]
    if isinstance(wacc, Unset):
        json_wacc = UNSET
    else:
        json_wacc = wacc
    params["wacc"] = json_wacc

    json_risk_free: Union[None, Unset, float]
    if isinstance(risk_free, Unset):
        json_risk_free = UNSET
    else:
        json_risk_free = risk_free
    params["risk_free"] = json_risk_free

    json_erp: Union[None, Unset, float]
    if isinstance(erp, Unset):
        json_erp = UNSET
    else:
        json_erp = erp
    params["erp"] = json_erp

    json_unlevered_beta: Union[None, Unset, float]
    if isinstance(unlevered_beta, Unset):
        json_unlevered_beta = UNSET
    else:
        json_unlevered_beta = unlevered_beta
    params["unlevered_beta"] = json_unlevered_beta

    json_industry: Union[None, Unset, str]
    if isinstance(industry, Unset):
        json_industry = UNSET
    else:
        json_industry = industry
    params["industry"] = json_industry

    json_debt_to_equity: Union[None, Unset, float]
    if isinstance(debt_to_equity, Unset):
        json_debt_to_equity = UNSET
    else:
        json_debt_to_equity = debt_to_equity
    params["debt_to_equity"] = json_debt_to_equity

    json_credit_spread: Union[None, Unset, float]
    if isinstance(credit_spread, Unset):
        json_credit_spread = UNSET
    else:
        json_credit_spread = credit_spread
    params["credit_spread"] = json_credit_spread

    json_cost_of_debt: Union[None, Unset, float]
    if isinstance(cost_of_debt, Unset):
        json_cost_of_debt = UNSET
    else:
        json_cost_of_debt = cost_of_debt
    params["cost_of_debt"] = json_cost_of_debt

    json_ronic: Union[None, Unset, float]
    if isinstance(ronic, Unset):
        json_ronic = UNSET
    else:
        json_ronic = ronic
    params["ronic"] = json_ronic

    json_terminal_method: Union[None, Unset, str]
    if isinstance(terminal_method, Unset):
        json_terminal_method = UNSET
    elif isinstance(terminal_method, DcfGetV1CompaniesKeyAnalysisDcfGetTerminalMethodType0):
        json_terminal_method = terminal_method.value
    else:
        json_terminal_method = terminal_method
    params["terminal_method"] = json_terminal_method

    json_exit_multiple: Union[None, Unset, float]
    if isinstance(exit_multiple, Unset):
        json_exit_multiple = UNSET
    else:
        json_exit_multiple = exit_multiple
    params["exit_multiple"] = json_exit_multiple

    json_mid_year: Union[None, Unset, bool]
    if isinstance(mid_year, Unset):
        json_mid_year = UNSET
    else:
        json_mid_year = mid_year
    params["mid_year"] = json_mid_year

    json_net_debt: Union[None, Unset, float]
    if isinstance(net_debt, Unset):
        json_net_debt = UNSET
    else:
        json_net_debt = net_debt
    params["net_debt"] = json_net_debt

    json_include_pensions: Union[None, Unset, bool]
    if isinstance(include_pensions, Unset):
        json_include_pensions = UNSET
    else:
        json_include_pensions = include_pensions
    params["include_pensions"] = json_include_pensions

    json_shares: Union[None, Unset, float]
    if isinstance(shares, Unset):
        json_shares = UNSET
    else:
        json_shares = shares
    params["shares"] = json_shares

    json_base_year: Union[None, Unset, int]
    if isinstance(base_year, Unset):
        json_base_year = UNSET
    else:
        json_base_year = base_year
    params["base_year"] = json_base_year

    json_price: Union[None, Unset, float]
    if isinstance(price, Unset):
        json_price = UNSET
    else:
        json_price = price
    params["price"] = json_price

    json_use_market: Union[None, Unset, bool]
    if isinstance(use_market, Unset):
        json_use_market = UNSET
    else:
        json_use_market = use_market
    params["use_market"] = json_use_market


    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}


    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/v1/companies/{key}/analysis/dcf".format(key=key,),
        "params": params,
    }


    return _kwargs


def _parse_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Optional[Union[Any, Problem]]:
    if response.status_code == 200:
        response_200 = response.json()
        return response_200
    if response.status_code == 422:
        response_422 = Problem.from_dict(response.json())



        return response_422
    if response.status_code == 429:
        response_429 = Problem.from_dict(response.json())



        return response_429
    if client.raise_on_unexpected_status:
        raise errors.UnexpectedStatus(response.status_code, response.content)
    else:
        return None


def _build_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Response[Union[Any, Problem]]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    key: str,
    *,
    client: Union[AuthenticatedClient, Client],
    years: Union[None, Unset, int] = UNSET,
    growth_start: Union[None, Unset, float] = UNSET,
    terminal_growth: Union[None, Unset, float] = UNSET,
    margin_start: Union[None, Unset, float] = UNSET,
    margin_target: Union[None, Unset, float] = UNSET,
    tax_rate: Union[None, Unset, float] = UNSET,
    capex_pct: Union[None, Unset, float] = UNSET,
    da_pct: Union[None, Unset, float] = UNSET,
    nwc_pct: Union[None, Unset, float] = UNSET,
    wacc: Union[None, Unset, float] = UNSET,
    risk_free: Union[None, Unset, float] = UNSET,
    erp: Union[None, Unset, float] = UNSET,
    unlevered_beta: Union[None, Unset, float] = UNSET,
    industry: Union[None, Unset, str] = UNSET,
    debt_to_equity: Union[None, Unset, float] = UNSET,
    credit_spread: Union[None, Unset, float] = UNSET,
    cost_of_debt: Union[None, Unset, float] = UNSET,
    ronic: Union[None, Unset, float] = UNSET,
    terminal_method: Union[DcfGetV1CompaniesKeyAnalysisDcfGetTerminalMethodType0, None, Unset] = UNSET,
    exit_multiple: Union[None, Unset, float] = UNSET,
    mid_year: Union[None, Unset, bool] = UNSET,
    net_debt: Union[None, Unset, float] = UNSET,
    include_pensions: Union[None, Unset, bool] = UNSET,
    shares: Union[None, Unset, float] = UNSET,
    base_year: Union[None, Unset, int] = UNSET,
    price: Union[None, Unset, float] = UNSET,
    use_market: Union[None, Unset, bool] = UNSET,

) -> Response[Union[Any, Problem]]:
    """ Dcf Get

     DCF with default assumptions; any assumption can be overridden via query parameters (decimals: 0.02
    = 2%).

    Args:
        key (str):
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
        terminal_method (Union[DcfGetV1CompaniesKeyAnalysisDcfGetTerminalMethodType0, None,
            Unset]):
        exit_multiple (Union[None, Unset, float]):
        mid_year (Union[None, Unset, bool]):
        net_debt (Union[None, Unset, float]):
        include_pensions (Union[None, Unset, bool]):
        shares (Union[None, Unset, float]):
        base_year (Union[None, Unset, int]):
        price (Union[None, Unset, float]):
        use_market (Union[None, Unset, bool]):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Any, Problem]]
     """


    kwargs = _get_kwargs(
        key=key,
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
base_year=base_year,
price=price,
use_market=use_market,

    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)

def sync(
    key: str,
    *,
    client: Union[AuthenticatedClient, Client],
    years: Union[None, Unset, int] = UNSET,
    growth_start: Union[None, Unset, float] = UNSET,
    terminal_growth: Union[None, Unset, float] = UNSET,
    margin_start: Union[None, Unset, float] = UNSET,
    margin_target: Union[None, Unset, float] = UNSET,
    tax_rate: Union[None, Unset, float] = UNSET,
    capex_pct: Union[None, Unset, float] = UNSET,
    da_pct: Union[None, Unset, float] = UNSET,
    nwc_pct: Union[None, Unset, float] = UNSET,
    wacc: Union[None, Unset, float] = UNSET,
    risk_free: Union[None, Unset, float] = UNSET,
    erp: Union[None, Unset, float] = UNSET,
    unlevered_beta: Union[None, Unset, float] = UNSET,
    industry: Union[None, Unset, str] = UNSET,
    debt_to_equity: Union[None, Unset, float] = UNSET,
    credit_spread: Union[None, Unset, float] = UNSET,
    cost_of_debt: Union[None, Unset, float] = UNSET,
    ronic: Union[None, Unset, float] = UNSET,
    terminal_method: Union[DcfGetV1CompaniesKeyAnalysisDcfGetTerminalMethodType0, None, Unset] = UNSET,
    exit_multiple: Union[None, Unset, float] = UNSET,
    mid_year: Union[None, Unset, bool] = UNSET,
    net_debt: Union[None, Unset, float] = UNSET,
    include_pensions: Union[None, Unset, bool] = UNSET,
    shares: Union[None, Unset, float] = UNSET,
    base_year: Union[None, Unset, int] = UNSET,
    price: Union[None, Unset, float] = UNSET,
    use_market: Union[None, Unset, bool] = UNSET,

) -> Optional[Union[Any, Problem]]:
    """ Dcf Get

     DCF with default assumptions; any assumption can be overridden via query parameters (decimals: 0.02
    = 2%).

    Args:
        key (str):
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
        terminal_method (Union[DcfGetV1CompaniesKeyAnalysisDcfGetTerminalMethodType0, None,
            Unset]):
        exit_multiple (Union[None, Unset, float]):
        mid_year (Union[None, Unset, bool]):
        net_debt (Union[None, Unset, float]):
        include_pensions (Union[None, Unset, bool]):
        shares (Union[None, Unset, float]):
        base_year (Union[None, Unset, int]):
        price (Union[None, Unset, float]):
        use_market (Union[None, Unset, bool]):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Any, Problem]
     """


    return sync_detailed(
        key=key,
client=client,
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
base_year=base_year,
price=price,
use_market=use_market,

    ).parsed

async def asyncio_detailed(
    key: str,
    *,
    client: Union[AuthenticatedClient, Client],
    years: Union[None, Unset, int] = UNSET,
    growth_start: Union[None, Unset, float] = UNSET,
    terminal_growth: Union[None, Unset, float] = UNSET,
    margin_start: Union[None, Unset, float] = UNSET,
    margin_target: Union[None, Unset, float] = UNSET,
    tax_rate: Union[None, Unset, float] = UNSET,
    capex_pct: Union[None, Unset, float] = UNSET,
    da_pct: Union[None, Unset, float] = UNSET,
    nwc_pct: Union[None, Unset, float] = UNSET,
    wacc: Union[None, Unset, float] = UNSET,
    risk_free: Union[None, Unset, float] = UNSET,
    erp: Union[None, Unset, float] = UNSET,
    unlevered_beta: Union[None, Unset, float] = UNSET,
    industry: Union[None, Unset, str] = UNSET,
    debt_to_equity: Union[None, Unset, float] = UNSET,
    credit_spread: Union[None, Unset, float] = UNSET,
    cost_of_debt: Union[None, Unset, float] = UNSET,
    ronic: Union[None, Unset, float] = UNSET,
    terminal_method: Union[DcfGetV1CompaniesKeyAnalysisDcfGetTerminalMethodType0, None, Unset] = UNSET,
    exit_multiple: Union[None, Unset, float] = UNSET,
    mid_year: Union[None, Unset, bool] = UNSET,
    net_debt: Union[None, Unset, float] = UNSET,
    include_pensions: Union[None, Unset, bool] = UNSET,
    shares: Union[None, Unset, float] = UNSET,
    base_year: Union[None, Unset, int] = UNSET,
    price: Union[None, Unset, float] = UNSET,
    use_market: Union[None, Unset, bool] = UNSET,

) -> Response[Union[Any, Problem]]:
    """ Dcf Get

     DCF with default assumptions; any assumption can be overridden via query parameters (decimals: 0.02
    = 2%).

    Args:
        key (str):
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
        terminal_method (Union[DcfGetV1CompaniesKeyAnalysisDcfGetTerminalMethodType0, None,
            Unset]):
        exit_multiple (Union[None, Unset, float]):
        mid_year (Union[None, Unset, bool]):
        net_debt (Union[None, Unset, float]):
        include_pensions (Union[None, Unset, bool]):
        shares (Union[None, Unset, float]):
        base_year (Union[None, Unset, int]):
        price (Union[None, Unset, float]):
        use_market (Union[None, Unset, bool]):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Any, Problem]]
     """


    kwargs = _get_kwargs(
        key=key,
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
base_year=base_year,
price=price,
use_market=use_market,

    )

    response = await client.get_async_httpx_client().request(
        **kwargs
    )

    return _build_response(client=client, response=response)

async def asyncio(
    key: str,
    *,
    client: Union[AuthenticatedClient, Client],
    years: Union[None, Unset, int] = UNSET,
    growth_start: Union[None, Unset, float] = UNSET,
    terminal_growth: Union[None, Unset, float] = UNSET,
    margin_start: Union[None, Unset, float] = UNSET,
    margin_target: Union[None, Unset, float] = UNSET,
    tax_rate: Union[None, Unset, float] = UNSET,
    capex_pct: Union[None, Unset, float] = UNSET,
    da_pct: Union[None, Unset, float] = UNSET,
    nwc_pct: Union[None, Unset, float] = UNSET,
    wacc: Union[None, Unset, float] = UNSET,
    risk_free: Union[None, Unset, float] = UNSET,
    erp: Union[None, Unset, float] = UNSET,
    unlevered_beta: Union[None, Unset, float] = UNSET,
    industry: Union[None, Unset, str] = UNSET,
    debt_to_equity: Union[None, Unset, float] = UNSET,
    credit_spread: Union[None, Unset, float] = UNSET,
    cost_of_debt: Union[None, Unset, float] = UNSET,
    ronic: Union[None, Unset, float] = UNSET,
    terminal_method: Union[DcfGetV1CompaniesKeyAnalysisDcfGetTerminalMethodType0, None, Unset] = UNSET,
    exit_multiple: Union[None, Unset, float] = UNSET,
    mid_year: Union[None, Unset, bool] = UNSET,
    net_debt: Union[None, Unset, float] = UNSET,
    include_pensions: Union[None, Unset, bool] = UNSET,
    shares: Union[None, Unset, float] = UNSET,
    base_year: Union[None, Unset, int] = UNSET,
    price: Union[None, Unset, float] = UNSET,
    use_market: Union[None, Unset, bool] = UNSET,

) -> Optional[Union[Any, Problem]]:
    """ Dcf Get

     DCF with default assumptions; any assumption can be overridden via query parameters (decimals: 0.02
    = 2%).

    Args:
        key (str):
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
        terminal_method (Union[DcfGetV1CompaniesKeyAnalysisDcfGetTerminalMethodType0, None,
            Unset]):
        exit_multiple (Union[None, Unset, float]):
        mid_year (Union[None, Unset, bool]):
        net_debt (Union[None, Unset, float]):
        include_pensions (Union[None, Unset, bool]):
        shares (Union[None, Unset, float]):
        base_year (Union[None, Unset, int]):
        price (Union[None, Unset, float]):
        use_market (Union[None, Unset, bool]):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Any, Problem]
     """


    return (await asyncio_detailed(
        key=key,
client=client,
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
base_year=base_year,
price=price,
use_market=use_market,

    )).parsed
