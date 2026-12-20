from http import HTTPStatus
from typing import Any, Optional, Union, cast

import httpx

from ...client import AuthenticatedClient, Client
from ...types import Response, UNSET
from ... import errors

from ...models.problem import Problem
from ...types import UNSET, Unset
from typing import cast
from typing import cast, Union
from typing import Union



def _get_kwargs(
    key: str,
    *,
    points: Union[Unset, int] = 10,
    terminal_growth: Union[None, Unset, float] = UNSET,
    margin_target: Union[None, Unset, float] = UNSET,
    wacc: Union[None, Unset, float] = UNSET,
    years: Union[None, Unset, int] = UNSET,

) -> dict[str, Any]:
    

    

    params: dict[str, Any] = {}

    params["points"] = points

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

    json_years: Union[None, Unset, int]
    if isinstance(years, Unset):
        json_years = UNSET
    else:
        json_years = years
    params["years"] = json_years


    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}


    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/v1/companies/{key}/analysis/fair-value-history".format(key=key,),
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
    points: Union[Unset, int] = 10,
    terminal_growth: Union[None, Unset, float] = UNSET,
    margin_target: Union[None, Unset, float] = UNSET,
    wacc: Union[None, Unset, float] = UNSET,
    years: Union[None, Unset, int] = UNSET,

) -> Response[Union[Any, Problem]]:
    """ Fair Value History

     Point-in-time DCF per fiscal year: only figures published by the report date and that day's risk-
    free rate.
    Optional overrides apply to every point. Values: bear / base / bull per share (or equity /
    enterprise value).

    Args:
        key (str):
        points (Union[Unset, int]):  Default: 10.
        terminal_growth (Union[None, Unset, float]):
        margin_target (Union[None, Unset, float]):
        wacc (Union[None, Unset, float]):
        years (Union[None, Unset, int]):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Any, Problem]]
     """


    kwargs = _get_kwargs(
        key=key,
points=points,
terminal_growth=terminal_growth,
margin_target=margin_target,
wacc=wacc,
years=years,

    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)

def sync(
    key: str,
    *,
    client: Union[AuthenticatedClient, Client],
    points: Union[Unset, int] = 10,
    terminal_growth: Union[None, Unset, float] = UNSET,
    margin_target: Union[None, Unset, float] = UNSET,
    wacc: Union[None, Unset, float] = UNSET,
    years: Union[None, Unset, int] = UNSET,

) -> Optional[Union[Any, Problem]]:
    """ Fair Value History

     Point-in-time DCF per fiscal year: only figures published by the report date and that day's risk-
    free rate.
    Optional overrides apply to every point. Values: bear / base / bull per share (or equity /
    enterprise value).

    Args:
        key (str):
        points (Union[Unset, int]):  Default: 10.
        terminal_growth (Union[None, Unset, float]):
        margin_target (Union[None, Unset, float]):
        wacc (Union[None, Unset, float]):
        years (Union[None, Unset, int]):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Any, Problem]
     """


    return sync_detailed(
        key=key,
client=client,
points=points,
terminal_growth=terminal_growth,
margin_target=margin_target,
wacc=wacc,
years=years,

    ).parsed

async def asyncio_detailed(
    key: str,
    *,
    client: Union[AuthenticatedClient, Client],
    points: Union[Unset, int] = 10,
    terminal_growth: Union[None, Unset, float] = UNSET,
    margin_target: Union[None, Unset, float] = UNSET,
    wacc: Union[None, Unset, float] = UNSET,
    years: Union[None, Unset, int] = UNSET,

) -> Response[Union[Any, Problem]]:
    """ Fair Value History

     Point-in-time DCF per fiscal year: only figures published by the report date and that day's risk-
    free rate.
    Optional overrides apply to every point. Values: bear / base / bull per share (or equity /
    enterprise value).

    Args:
        key (str):
        points (Union[Unset, int]):  Default: 10.
        terminal_growth (Union[None, Unset, float]):
        margin_target (Union[None, Unset, float]):
        wacc (Union[None, Unset, float]):
        years (Union[None, Unset, int]):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Any, Problem]]
     """


    kwargs = _get_kwargs(
        key=key,
points=points,
terminal_growth=terminal_growth,
margin_target=margin_target,
wacc=wacc,
years=years,

    )

    response = await client.get_async_httpx_client().request(
        **kwargs
    )

    return _build_response(client=client, response=response)

async def asyncio(
    key: str,
    *,
    client: Union[AuthenticatedClient, Client],
    points: Union[Unset, int] = 10,
    terminal_growth: Union[None, Unset, float] = UNSET,
    margin_target: Union[None, Unset, float] = UNSET,
    wacc: Union[None, Unset, float] = UNSET,
    years: Union[None, Unset, int] = UNSET,

) -> Optional[Union[Any, Problem]]:
    """ Fair Value History

     Point-in-time DCF per fiscal year: only figures published by the report date and that day's risk-
    free rate.
    Optional overrides apply to every point. Values: bear / base / bull per share (or equity /
    enterprise value).

    Args:
        key (str):
        points (Union[Unset, int]):  Default: 10.
        terminal_growth (Union[None, Unset, float]):
        margin_target (Union[None, Unset, float]):
        wacc (Union[None, Unset, float]):
        years (Union[None, Unset, int]):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Any, Problem]
     """


    return (await asyncio_detailed(
        key=key,
client=client,
points=points,
terminal_growth=terminal_growth,
margin_target=margin_target,
wacc=wacc,
years=years,

    )).parsed
