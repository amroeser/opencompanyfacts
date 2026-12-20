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
    *,
    index: Union[None, Unset, str] = UNSET,
    oics: Union[None, Unset, str] = UNSET,

) -> dict[str, Any]:
    

    

    params: dict[str, Any] = {}

    json_index: Union[None, Unset, str]
    if isinstance(index, Unset):
        json_index = UNSET
    else:
        json_index = index
    params["index"] = json_index

    json_oics: Union[None, Unset, str]
    if isinstance(oics, Unset):
        json_oics = UNSET
    else:
        json_oics = oics
    params["oics"] = json_oics


    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}


    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/v1/monitor",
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
    index: Union[None, Unset, str] = UNSET,
    oics: Union[None, Unset, str] = UNSET,

) -> Response[Union[Any, Problem]]:
    """ Sector Monitor

     Sector/index valuation monitor: per-company fundamentals and (with prices) multiples, medians,
    10-year
    historical median multiples and equally weighted performance.

    Args:
        index (Union[None, Unset, str]):
        oics (Union[None, Unset, str]):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Any, Problem]]
     """


    kwargs = _get_kwargs(
        index=index,
oics=oics,

    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)

def sync(
    *,
    client: Union[AuthenticatedClient, Client],
    index: Union[None, Unset, str] = UNSET,
    oics: Union[None, Unset, str] = UNSET,

) -> Optional[Union[Any, Problem]]:
    """ Sector Monitor

     Sector/index valuation monitor: per-company fundamentals and (with prices) multiples, medians,
    10-year
    historical median multiples and equally weighted performance.

    Args:
        index (Union[None, Unset, str]):
        oics (Union[None, Unset, str]):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Any, Problem]
     """


    return sync_detailed(
        client=client,
index=index,
oics=oics,

    ).parsed

async def asyncio_detailed(
    *,
    client: Union[AuthenticatedClient, Client],
    index: Union[None, Unset, str] = UNSET,
    oics: Union[None, Unset, str] = UNSET,

) -> Response[Union[Any, Problem]]:
    """ Sector Monitor

     Sector/index valuation monitor: per-company fundamentals and (with prices) multiples, medians,
    10-year
    historical median multiples and equally weighted performance.

    Args:
        index (Union[None, Unset, str]):
        oics (Union[None, Unset, str]):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Any, Problem]]
     """


    kwargs = _get_kwargs(
        index=index,
oics=oics,

    )

    response = await client.get_async_httpx_client().request(
        **kwargs
    )

    return _build_response(client=client, response=response)

async def asyncio(
    *,
    client: Union[AuthenticatedClient, Client],
    index: Union[None, Unset, str] = UNSET,
    oics: Union[None, Unset, str] = UNSET,

) -> Optional[Union[Any, Problem]]:
    """ Sector Monitor

     Sector/index valuation monitor: per-company fundamentals and (with prices) multiples, medians,
    10-year
    historical median multiples and equally weighted performance.

    Args:
        index (Union[None, Unset, str]):
        oics (Union[None, Unset, str]):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Any, Problem]
     """


    return (await asyncio_detailed(
        client=client,
index=index,
oics=oics,

    )).parsed
