from http import HTTPStatus
from typing import Any, Optional, Union, cast

import httpx

from ...client import AuthenticatedClient, Client
from ...types import Response, UNSET
from ... import errors

from ...models.problem import Problem
from ...types import UNSET, Unset
from dateutil.parser import isoparse
from typing import cast
from typing import cast, Union
from typing import Union
import datetime



def _get_kwargs(
    *,
    valuation_date: Union[None, Unset, datetime.date] = UNSET,
    growth: Union[Unset, float] = 0.0,

) -> dict[str, Any]:
    

    

    params: dict[str, Any] = {}

    json_valuation_date: Union[None, Unset, str]
    if isinstance(valuation_date, Unset):
        json_valuation_date = UNSET
    elif isinstance(valuation_date, datetime.date):
        json_valuation_date = valuation_date.isoformat()
    else:
        json_valuation_date = valuation_date
    params["valuation_date"] = json_valuation_date

    params["growth"] = growth


    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}


    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/v1/valuation/base-rate",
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
    *,
    client: Union[AuthenticatedClient, Client],
    valuation_date: Union[None, Unset, datetime.date] = UNSET,
    growth: Union[Unset, float] = 0.0,

) -> Response[Union[Any, Problem]]:
    """ Base Rate

     IDW Basiszinssatz from the Deutsche Bundesbank Svensson yield curve: 3-month average, present-value-
    equivalent
    uniform rate, rounded (1/4 pp; 0.1 pp below 1%).

    Args:
        valuation_date (Union[None, Unset, datetime.date]):
        growth (Union[Unset, float]):  Default: 0.0.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Any, Problem]]
     """


    kwargs = _get_kwargs(
        valuation_date=valuation_date,
growth=growth,

    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)

def sync(
    *,
    client: Union[AuthenticatedClient, Client],
    valuation_date: Union[None, Unset, datetime.date] = UNSET,
    growth: Union[Unset, float] = 0.0,

) -> Optional[Union[Any, Problem]]:
    """ Base Rate

     IDW Basiszinssatz from the Deutsche Bundesbank Svensson yield curve: 3-month average, present-value-
    equivalent
    uniform rate, rounded (1/4 pp; 0.1 pp below 1%).

    Args:
        valuation_date (Union[None, Unset, datetime.date]):
        growth (Union[Unset, float]):  Default: 0.0.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Any, Problem]
     """


    return sync_detailed(
        client=client,
valuation_date=valuation_date,
growth=growth,

    ).parsed

async def asyncio_detailed(
    *,
    client: Union[AuthenticatedClient, Client],
    valuation_date: Union[None, Unset, datetime.date] = UNSET,
    growth: Union[Unset, float] = 0.0,

) -> Response[Union[Any, Problem]]:
    """ Base Rate

     IDW Basiszinssatz from the Deutsche Bundesbank Svensson yield curve: 3-month average, present-value-
    equivalent
    uniform rate, rounded (1/4 pp; 0.1 pp below 1%).

    Args:
        valuation_date (Union[None, Unset, datetime.date]):
        growth (Union[Unset, float]):  Default: 0.0.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Any, Problem]]
     """


    kwargs = _get_kwargs(
        valuation_date=valuation_date,
growth=growth,

    )

    response = await client.get_async_httpx_client().request(
        **kwargs
    )

    return _build_response(client=client, response=response)

async def asyncio(
    *,
    client: Union[AuthenticatedClient, Client],
    valuation_date: Union[None, Unset, datetime.date] = UNSET,
    growth: Union[Unset, float] = 0.0,

) -> Optional[Union[Any, Problem]]:
    """ Base Rate

     IDW Basiszinssatz from the Deutsche Bundesbank Svensson yield curve: 3-month average, present-value-
    equivalent
    uniform rate, rounded (1/4 pp; 0.1 pp below 1%).

    Args:
        valuation_date (Union[None, Unset, datetime.date]):
        growth (Union[Unset, float]):  Default: 0.0.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Any, Problem]
     """


    return (await asyncio_detailed(
        client=client,
valuation_date=valuation_date,
growth=growth,

    )).parsed
