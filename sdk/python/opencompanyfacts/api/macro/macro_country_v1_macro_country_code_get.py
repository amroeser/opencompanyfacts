from http import HTTPStatus
from typing import Any, Optional, Union, cast

import httpx

from ...client import AuthenticatedClient, Client
from ...types import Response, UNSET
from ... import errors

from ...models.country_page import CountryPage
from ...models.problem import Problem
from ...types import UNSET, Unset
from dateutil.parser import isoparse
from typing import cast
from typing import cast, Union
from typing import Union
import datetime



def _get_kwargs(
    code: str,
    *,
    start: Union[None, Unset, datetime.date] = UNSET,

) -> dict[str, Any]:
    

    

    params: dict[str, Any] = {}

    json_start: Union[None, Unset, str]
    if isinstance(start, Unset):
        json_start = UNSET
    elif isinstance(start, datetime.date):
        json_start = start.isoformat()
    else:
        json_start = start
    params["start"] = json_start


    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}


    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/v1/macro/country/{code}".format(code=code,),
        "params": params,
    }


    return _kwargs


def _parse_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Optional[Union[CountryPage, Problem]]:
    if response.status_code == 200:
        response_200 = CountryPage.from_dict(response.json())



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


def _build_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Response[Union[CountryPage, Problem]]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    code: str,
    *,
    client: Union[AuthenticatedClient, Client],
    start: Union[None, Unset, datetime.date] = UNSET,

) -> Response[Union[CountryPage, Problem]]:
    """ Macro Country

     One country's dashboard: per indicator the headline series (first source in the indicator's priority
    with data) with
    observations, latest and previous value, change, and the alternative series from other sources.

    Args:
        code (str):
        start (Union[None, Unset, datetime.date]): First period to return, default 25 years back

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[CountryPage, Problem]]
     """


    kwargs = _get_kwargs(
        code=code,
start=start,

    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)

def sync(
    code: str,
    *,
    client: Union[AuthenticatedClient, Client],
    start: Union[None, Unset, datetime.date] = UNSET,

) -> Optional[Union[CountryPage, Problem]]:
    """ Macro Country

     One country's dashboard: per indicator the headline series (first source in the indicator's priority
    with data) with
    observations, latest and previous value, change, and the alternative series from other sources.

    Args:
        code (str):
        start (Union[None, Unset, datetime.date]): First period to return, default 25 years back

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[CountryPage, Problem]
     """


    return sync_detailed(
        code=code,
client=client,
start=start,

    ).parsed

async def asyncio_detailed(
    code: str,
    *,
    client: Union[AuthenticatedClient, Client],
    start: Union[None, Unset, datetime.date] = UNSET,

) -> Response[Union[CountryPage, Problem]]:
    """ Macro Country

     One country's dashboard: per indicator the headline series (first source in the indicator's priority
    with data) with
    observations, latest and previous value, change, and the alternative series from other sources.

    Args:
        code (str):
        start (Union[None, Unset, datetime.date]): First period to return, default 25 years back

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[CountryPage, Problem]]
     """


    kwargs = _get_kwargs(
        code=code,
start=start,

    )

    response = await client.get_async_httpx_client().request(
        **kwargs
    )

    return _build_response(client=client, response=response)

async def asyncio(
    code: str,
    *,
    client: Union[AuthenticatedClient, Client],
    start: Union[None, Unset, datetime.date] = UNSET,

) -> Optional[Union[CountryPage, Problem]]:
    """ Macro Country

     One country's dashboard: per indicator the headline series (first source in the indicator's priority
    with data) with
    observations, latest and previous value, change, and the alternative series from other sources.

    Args:
        code (str):
        start (Union[None, Unset, datetime.date]): First period to return, default 25 years back

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[CountryPage, Problem]
     """


    return (await asyncio_detailed(
        code=code,
client=client,
start=start,

    )).parsed
