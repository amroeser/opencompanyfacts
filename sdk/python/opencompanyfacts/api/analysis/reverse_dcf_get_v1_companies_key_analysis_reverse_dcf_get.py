from http import HTTPStatus
from typing import Any, Optional, Union, cast

import httpx

from ...client import AuthenticatedClient, Client
from ...types import Response, UNSET
from ... import errors

from ...models.problem import Problem
from ...models.reverse_dcf_get_v1_companies_key_analysis_reverse_dcf_get_solve_for import ReverseDcfGetV1CompaniesKeyAnalysisReverseDcfGetSolveFor
from ...types import UNSET, Unset
from typing import cast
from typing import cast, Union
from typing import Union



def _get_kwargs(
    key: str,
    *,
    price: Union[None, Unset, float] = UNSET,
    market_cap: Union[None, Unset, float] = UNSET,
    solve_for: Union[Unset, ReverseDcfGetV1CompaniesKeyAnalysisReverseDcfGetSolveFor] = ReverseDcfGetV1CompaniesKeyAnalysisReverseDcfGetSolveFor.BOTH,
    years: Union[None, Unset, int] = UNSET,
    growth_start: Union[None, Unset, float] = UNSET,
    terminal_growth: Union[None, Unset, float] = UNSET,
    margin_target: Union[None, Unset, float] = UNSET,
    wacc: Union[None, Unset, float] = UNSET,
    net_debt: Union[None, Unset, float] = UNSET,

) -> dict[str, Any]:
    

    

    params: dict[str, Any] = {}

    json_price: Union[None, Unset, float]
    if isinstance(price, Unset):
        json_price = UNSET
    else:
        json_price = price
    params["price"] = json_price

    json_market_cap: Union[None, Unset, float]
    if isinstance(market_cap, Unset):
        json_market_cap = UNSET
    else:
        json_market_cap = market_cap
    params["market_cap"] = json_market_cap

    json_solve_for: Union[Unset, str] = UNSET
    if not isinstance(solve_for, Unset):
        json_solve_for = solve_for.value

    params["solve_for"] = json_solve_for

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

    json_margin_target: Union[None, Unset, float]
    if isinstance(margin_target, Unset):
        json_margin_target = UNSET
    else:
        json_margin_target = margin_target
    params["margin_target"] = json_margin_target

    json_wacc: Union[None, Unset, float]
    if isinstance(wacc, Unset):
        json_wacc = UNSET
    else:
        json_wacc = wacc
    params["wacc"] = json_wacc

    json_net_debt: Union[None, Unset, float]
    if isinstance(net_debt, Unset):
        json_net_debt = UNSET
    else:
        json_net_debt = net_debt
    params["net_debt"] = json_net_debt


    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}


    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/v1/companies/{key}/analysis/reverse-dcf".format(key=key,),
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
    price: Union[None, Unset, float] = UNSET,
    market_cap: Union[None, Unset, float] = UNSET,
    solve_for: Union[Unset, ReverseDcfGetV1CompaniesKeyAnalysisReverseDcfGetSolveFor] = ReverseDcfGetV1CompaniesKeyAnalysisReverseDcfGetSolveFor.BOTH,
    years: Union[None, Unset, int] = UNSET,
    growth_start: Union[None, Unset, float] = UNSET,
    terminal_growth: Union[None, Unset, float] = UNSET,
    margin_target: Union[None, Unset, float] = UNSET,
    wacc: Union[None, Unset, float] = UNSET,
    net_debt: Union[None, Unset, float] = UNSET,

) -> Response[Union[Any, Problem]]:
    """ Reverse Dcf Get

     Same as the POST variant, with the price and the main overrides as query parameters (a simple
    request:
    browsers send it without a CORS preflight).

    Args:
        key (str):
        price (Union[None, Unset, float]):
        market_cap (Union[None, Unset, float]):
        solve_for (Union[Unset, ReverseDcfGetV1CompaniesKeyAnalysisReverseDcfGetSolveFor]):
            Default: ReverseDcfGetV1CompaniesKeyAnalysisReverseDcfGetSolveFor.BOTH.
        years (Union[None, Unset, int]):
        growth_start (Union[None, Unset, float]):
        terminal_growth (Union[None, Unset, float]):
        margin_target (Union[None, Unset, float]):
        wacc (Union[None, Unset, float]):
        net_debt (Union[None, Unset, float]):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Any, Problem]]
     """


    kwargs = _get_kwargs(
        key=key,
price=price,
market_cap=market_cap,
solve_for=solve_for,
years=years,
growth_start=growth_start,
terminal_growth=terminal_growth,
margin_target=margin_target,
wacc=wacc,
net_debt=net_debt,

    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)

def sync(
    key: str,
    *,
    client: Union[AuthenticatedClient, Client],
    price: Union[None, Unset, float] = UNSET,
    market_cap: Union[None, Unset, float] = UNSET,
    solve_for: Union[Unset, ReverseDcfGetV1CompaniesKeyAnalysisReverseDcfGetSolveFor] = ReverseDcfGetV1CompaniesKeyAnalysisReverseDcfGetSolveFor.BOTH,
    years: Union[None, Unset, int] = UNSET,
    growth_start: Union[None, Unset, float] = UNSET,
    terminal_growth: Union[None, Unset, float] = UNSET,
    margin_target: Union[None, Unset, float] = UNSET,
    wacc: Union[None, Unset, float] = UNSET,
    net_debt: Union[None, Unset, float] = UNSET,

) -> Optional[Union[Any, Problem]]:
    """ Reverse Dcf Get

     Same as the POST variant, with the price and the main overrides as query parameters (a simple
    request:
    browsers send it without a CORS preflight).

    Args:
        key (str):
        price (Union[None, Unset, float]):
        market_cap (Union[None, Unset, float]):
        solve_for (Union[Unset, ReverseDcfGetV1CompaniesKeyAnalysisReverseDcfGetSolveFor]):
            Default: ReverseDcfGetV1CompaniesKeyAnalysisReverseDcfGetSolveFor.BOTH.
        years (Union[None, Unset, int]):
        growth_start (Union[None, Unset, float]):
        terminal_growth (Union[None, Unset, float]):
        margin_target (Union[None, Unset, float]):
        wacc (Union[None, Unset, float]):
        net_debt (Union[None, Unset, float]):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Any, Problem]
     """


    return sync_detailed(
        key=key,
client=client,
price=price,
market_cap=market_cap,
solve_for=solve_for,
years=years,
growth_start=growth_start,
terminal_growth=terminal_growth,
margin_target=margin_target,
wacc=wacc,
net_debt=net_debt,

    ).parsed

async def asyncio_detailed(
    key: str,
    *,
    client: Union[AuthenticatedClient, Client],
    price: Union[None, Unset, float] = UNSET,
    market_cap: Union[None, Unset, float] = UNSET,
    solve_for: Union[Unset, ReverseDcfGetV1CompaniesKeyAnalysisReverseDcfGetSolveFor] = ReverseDcfGetV1CompaniesKeyAnalysisReverseDcfGetSolveFor.BOTH,
    years: Union[None, Unset, int] = UNSET,
    growth_start: Union[None, Unset, float] = UNSET,
    terminal_growth: Union[None, Unset, float] = UNSET,
    margin_target: Union[None, Unset, float] = UNSET,
    wacc: Union[None, Unset, float] = UNSET,
    net_debt: Union[None, Unset, float] = UNSET,

) -> Response[Union[Any, Problem]]:
    """ Reverse Dcf Get

     Same as the POST variant, with the price and the main overrides as query parameters (a simple
    request:
    browsers send it without a CORS preflight).

    Args:
        key (str):
        price (Union[None, Unset, float]):
        market_cap (Union[None, Unset, float]):
        solve_for (Union[Unset, ReverseDcfGetV1CompaniesKeyAnalysisReverseDcfGetSolveFor]):
            Default: ReverseDcfGetV1CompaniesKeyAnalysisReverseDcfGetSolveFor.BOTH.
        years (Union[None, Unset, int]):
        growth_start (Union[None, Unset, float]):
        terminal_growth (Union[None, Unset, float]):
        margin_target (Union[None, Unset, float]):
        wacc (Union[None, Unset, float]):
        net_debt (Union[None, Unset, float]):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Any, Problem]]
     """


    kwargs = _get_kwargs(
        key=key,
price=price,
market_cap=market_cap,
solve_for=solve_for,
years=years,
growth_start=growth_start,
terminal_growth=terminal_growth,
margin_target=margin_target,
wacc=wacc,
net_debt=net_debt,

    )

    response = await client.get_async_httpx_client().request(
        **kwargs
    )

    return _build_response(client=client, response=response)

async def asyncio(
    key: str,
    *,
    client: Union[AuthenticatedClient, Client],
    price: Union[None, Unset, float] = UNSET,
    market_cap: Union[None, Unset, float] = UNSET,
    solve_for: Union[Unset, ReverseDcfGetV1CompaniesKeyAnalysisReverseDcfGetSolveFor] = ReverseDcfGetV1CompaniesKeyAnalysisReverseDcfGetSolveFor.BOTH,
    years: Union[None, Unset, int] = UNSET,
    growth_start: Union[None, Unset, float] = UNSET,
    terminal_growth: Union[None, Unset, float] = UNSET,
    margin_target: Union[None, Unset, float] = UNSET,
    wacc: Union[None, Unset, float] = UNSET,
    net_debt: Union[None, Unset, float] = UNSET,

) -> Optional[Union[Any, Problem]]:
    """ Reverse Dcf Get

     Same as the POST variant, with the price and the main overrides as query parameters (a simple
    request:
    browsers send it without a CORS preflight).

    Args:
        key (str):
        price (Union[None, Unset, float]):
        market_cap (Union[None, Unset, float]):
        solve_for (Union[Unset, ReverseDcfGetV1CompaniesKeyAnalysisReverseDcfGetSolveFor]):
            Default: ReverseDcfGetV1CompaniesKeyAnalysisReverseDcfGetSolveFor.BOTH.
        years (Union[None, Unset, int]):
        growth_start (Union[None, Unset, float]):
        terminal_growth (Union[None, Unset, float]):
        margin_target (Union[None, Unset, float]):
        wacc (Union[None, Unset, float]):
        net_debt (Union[None, Unset, float]):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Any, Problem]
     """


    return (await asyncio_detailed(
        key=key,
client=client,
price=price,
market_cap=market_cap,
solve_for=solve_for,
years=years,
growth_start=growth_start,
terminal_growth=terminal_growth,
margin_target=margin_target,
wacc=wacc,
net_debt=net_debt,

    )).parsed
