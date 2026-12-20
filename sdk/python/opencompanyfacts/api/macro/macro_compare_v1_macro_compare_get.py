from http import HTTPStatus
from typing import Any, Optional, Union, cast

import httpx

from ...client import AuthenticatedClient, Client
from ...types import Response, UNSET
from ... import errors

from ...models.compare import Compare
from ...models.problem import Problem
from ...types import UNSET, Unset
from dateutil.parser import isoparse
from typing import cast
from typing import cast, Union
from typing import Union
import datetime



def _get_kwargs(
    *,
    indicator: str,
    countries: str,
    start: Union[None, Unset, datetime.date] = UNSET,
    source: Union[None, Unset, str] = UNSET,
    format_: Union[Unset, str] = 'json',

) -> dict[str, Any]:
    

    

    params: dict[str, Any] = {}

    params["indicator"] = indicator

    params["countries"] = countries

    json_start: Union[None, Unset, str]
    if isinstance(start, Unset):
        json_start = UNSET
    elif isinstance(start, datetime.date):
        json_start = start.isoformat()
    else:
        json_start = start
    params["start"] = json_start

    json_source: Union[None, Unset, str]
    if isinstance(source, Unset):
        json_source = UNSET
    else:
        json_source = source
    params["source"] = json_source

    params["format"] = format_


    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}


    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/v1/macro/compare",
        "params": params,
    }


    return _kwargs


def _parse_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Optional[Union[Compare, Problem]]:
    if response.status_code == 200:
        response_200 = Compare.from_dict(response.json())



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


def _build_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Response[Union[Compare, Problem]]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    *,
    client: Union[AuthenticatedClient, Client],
    indicator: str,
    countries: str,
    start: Union[None, Unset, datetime.date] = UNSET,
    source: Union[None, Unset, str] = UNSET,
    format_: Union[Unset, str] = 'json',

) -> Response[Union[Compare, Problem]]:
    """ Macro Compare

     Several countries on one indicator. Each country gets its headline series unless `source` forces one
    source,
    so the series stay comparable. `format=csv` returns long-format rows with source and licence on
    every row.

    Args:
        indicator (str):
        countries (str): comma list of country codes, at most 8
        start (Union[None, Unset, datetime.date]):
        source (Union[None, Unset, str]): force one source key (e.g. imf, wb, estat) for every
            country
        format_ (Union[Unset, str]):  Default: 'json'.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Compare, Problem]]
     """


    kwargs = _get_kwargs(
        indicator=indicator,
countries=countries,
start=start,
source=source,
format_=format_,

    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)

def sync(
    *,
    client: Union[AuthenticatedClient, Client],
    indicator: str,
    countries: str,
    start: Union[None, Unset, datetime.date] = UNSET,
    source: Union[None, Unset, str] = UNSET,
    format_: Union[Unset, str] = 'json',

) -> Optional[Union[Compare, Problem]]:
    """ Macro Compare

     Several countries on one indicator. Each country gets its headline series unless `source` forces one
    source,
    so the series stay comparable. `format=csv` returns long-format rows with source and licence on
    every row.

    Args:
        indicator (str):
        countries (str): comma list of country codes, at most 8
        start (Union[None, Unset, datetime.date]):
        source (Union[None, Unset, str]): force one source key (e.g. imf, wb, estat) for every
            country
        format_ (Union[Unset, str]):  Default: 'json'.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Compare, Problem]
     """


    return sync_detailed(
        client=client,
indicator=indicator,
countries=countries,
start=start,
source=source,
format_=format_,

    ).parsed

async def asyncio_detailed(
    *,
    client: Union[AuthenticatedClient, Client],
    indicator: str,
    countries: str,
    start: Union[None, Unset, datetime.date] = UNSET,
    source: Union[None, Unset, str] = UNSET,
    format_: Union[Unset, str] = 'json',

) -> Response[Union[Compare, Problem]]:
    """ Macro Compare

     Several countries on one indicator. Each country gets its headline series unless `source` forces one
    source,
    so the series stay comparable. `format=csv` returns long-format rows with source and licence on
    every row.

    Args:
        indicator (str):
        countries (str): comma list of country codes, at most 8
        start (Union[None, Unset, datetime.date]):
        source (Union[None, Unset, str]): force one source key (e.g. imf, wb, estat) for every
            country
        format_ (Union[Unset, str]):  Default: 'json'.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Compare, Problem]]
     """


    kwargs = _get_kwargs(
        indicator=indicator,
countries=countries,
start=start,
source=source,
format_=format_,

    )

    response = await client.get_async_httpx_client().request(
        **kwargs
    )

    return _build_response(client=client, response=response)

async def asyncio(
    *,
    client: Union[AuthenticatedClient, Client],
    indicator: str,
    countries: str,
    start: Union[None, Unset, datetime.date] = UNSET,
    source: Union[None, Unset, str] = UNSET,
    format_: Union[Unset, str] = 'json',

) -> Optional[Union[Compare, Problem]]:
    """ Macro Compare

     Several countries on one indicator. Each country gets its headline series unless `source` forces one
    source,
    so the series stay comparable. `format=csv` returns long-format rows with source and licence on
    every row.

    Args:
        indicator (str):
        countries (str): comma list of country codes, at most 8
        start (Union[None, Unset, datetime.date]):
        source (Union[None, Unset, str]): force one source key (e.g. imf, wb, estat) for every
            country
        format_ (Union[Unset, str]):  Default: 'json'.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Compare, Problem]
     """


    return (await asyncio_detailed(
        client=client,
indicator=indicator,
countries=countries,
start=start,
source=source,
format_=format_,

    )).parsed
