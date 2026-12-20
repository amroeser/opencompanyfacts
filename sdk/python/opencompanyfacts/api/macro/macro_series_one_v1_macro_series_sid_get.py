from http import HTTPStatus
from typing import Any, Optional, Union, cast

import httpx

from ...client import AuthenticatedClient, Client
from ...types import Response, UNSET
from ... import errors

from ...models.problem import Problem
from ...models.series_data import SeriesData
from ...types import UNSET, Unset
from dateutil.parser import isoparse
from typing import cast
from typing import cast, Union
from typing import Union
import datetime



def _get_kwargs(
    sid: str,
    *,
    start: Union[None, Unset, datetime.date] = UNSET,
    format_: Union[Unset, str] = 'json',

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

    params["format"] = format_


    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}


    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/v1/macro/series/{sid}".format(sid=sid,),
        "params": params,
    }


    return _kwargs


def _parse_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Optional[Union[Problem, SeriesData]]:
    if response.status_code == 200:
        response_200 = SeriesData.from_dict(response.json())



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


def _build_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Response[Union[Problem, SeriesData]]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    sid: str,
    *,
    client: Union[AuthenticatedClient, Client],
    start: Union[None, Unset, datetime.date] = UNSET,
    format_: Union[Unset, str] = 'json',

) -> Response[Union[Problem, SeriesData]]:
    """ Macro Series One

     One series with metadata (source, licence, projection start) and observations; `format=csv` for a
    download.

    Args:
        sid (str):
        start (Union[None, Unset, datetime.date]):
        format_ (Union[Unset, str]):  Default: 'json'.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Problem, SeriesData]]
     """


    kwargs = _get_kwargs(
        sid=sid,
start=start,
format_=format_,

    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)

def sync(
    sid: str,
    *,
    client: Union[AuthenticatedClient, Client],
    start: Union[None, Unset, datetime.date] = UNSET,
    format_: Union[Unset, str] = 'json',

) -> Optional[Union[Problem, SeriesData]]:
    """ Macro Series One

     One series with metadata (source, licence, projection start) and observations; `format=csv` for a
    download.

    Args:
        sid (str):
        start (Union[None, Unset, datetime.date]):
        format_ (Union[Unset, str]):  Default: 'json'.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Problem, SeriesData]
     """


    return sync_detailed(
        sid=sid,
client=client,
start=start,
format_=format_,

    ).parsed

async def asyncio_detailed(
    sid: str,
    *,
    client: Union[AuthenticatedClient, Client],
    start: Union[None, Unset, datetime.date] = UNSET,
    format_: Union[Unset, str] = 'json',

) -> Response[Union[Problem, SeriesData]]:
    """ Macro Series One

     One series with metadata (source, licence, projection start) and observations; `format=csv` for a
    download.

    Args:
        sid (str):
        start (Union[None, Unset, datetime.date]):
        format_ (Union[Unset, str]):  Default: 'json'.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Problem, SeriesData]]
     """


    kwargs = _get_kwargs(
        sid=sid,
start=start,
format_=format_,

    )

    response = await client.get_async_httpx_client().request(
        **kwargs
    )

    return _build_response(client=client, response=response)

async def asyncio(
    sid: str,
    *,
    client: Union[AuthenticatedClient, Client],
    start: Union[None, Unset, datetime.date] = UNSET,
    format_: Union[Unset, str] = 'json',

) -> Optional[Union[Problem, SeriesData]]:
    """ Macro Series One

     One series with metadata (source, licence, projection start) and observations; `format=csv` for a
    download.

    Args:
        sid (str):
        start (Union[None, Unset, datetime.date]):
        format_ (Union[Unset, str]):  Default: 'json'.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Problem, SeriesData]
     """


    return (await asyncio_detailed(
        sid=sid,
client=client,
start=start,
format_=format_,

    )).parsed
