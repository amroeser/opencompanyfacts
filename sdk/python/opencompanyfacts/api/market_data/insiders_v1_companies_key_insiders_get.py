from http import HTTPStatus
from typing import Any, Optional, Union, cast

import httpx

from ...client import AuthenticatedClient, Client
from ...types import Response, UNSET
from ... import errors

from ...models.insiders import Insiders
from ...models.problem import Problem
from ...types import UNSET, Unset
from typing import cast
from typing import cast, Union
from typing import Union



def _get_kwargs(
    key: str,
    *,
    limit: Union[Unset, int] = 100,
    code: Union[None, Unset, str] = UNSET,
    include_derivative: Union[Unset, bool] = False,

) -> dict[str, Any]:
    

    

    params: dict[str, Any] = {}

    params["limit"] = limit

    json_code: Union[None, Unset, str]
    if isinstance(code, Unset):
        json_code = UNSET
    else:
        json_code = code
    params["code"] = json_code

    params["include_derivative"] = include_derivative


    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}


    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/v1/companies/{key}/insiders".format(key=key,),
        "params": params,
    }


    return _kwargs


def _parse_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Optional[Union[Insiders, Problem]]:
    if response.status_code == 200:
        response_200 = Insiders.from_dict(response.json())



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


def _build_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Response[Union[Insiders, Problem]]:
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
    limit: Union[Unset, int] = 100,
    code: Union[None, Unset, str] = UNSET,
    include_derivative: Union[Unset, bool] = False,

) -> Response[Union[Insiders, Problem]]:
    """ Insiders

    Args:
        key (str):
        limit (Union[Unset, int]):  Default: 100.
        code (Union[None, Unset, str]):
        include_derivative (Union[Unset, bool]):  Default: False.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Insiders, Problem]]
     """


    kwargs = _get_kwargs(
        key=key,
limit=limit,
code=code,
include_derivative=include_derivative,

    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)

def sync(
    key: str,
    *,
    client: Union[AuthenticatedClient, Client],
    limit: Union[Unset, int] = 100,
    code: Union[None, Unset, str] = UNSET,
    include_derivative: Union[Unset, bool] = False,

) -> Optional[Union[Insiders, Problem]]:
    """ Insiders

    Args:
        key (str):
        limit (Union[Unset, int]):  Default: 100.
        code (Union[None, Unset, str]):
        include_derivative (Union[Unset, bool]):  Default: False.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Insiders, Problem]
     """


    return sync_detailed(
        key=key,
client=client,
limit=limit,
code=code,
include_derivative=include_derivative,

    ).parsed

async def asyncio_detailed(
    key: str,
    *,
    client: Union[AuthenticatedClient, Client],
    limit: Union[Unset, int] = 100,
    code: Union[None, Unset, str] = UNSET,
    include_derivative: Union[Unset, bool] = False,

) -> Response[Union[Insiders, Problem]]:
    """ Insiders

    Args:
        key (str):
        limit (Union[Unset, int]):  Default: 100.
        code (Union[None, Unset, str]):
        include_derivative (Union[Unset, bool]):  Default: False.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Insiders, Problem]]
     """


    kwargs = _get_kwargs(
        key=key,
limit=limit,
code=code,
include_derivative=include_derivative,

    )

    response = await client.get_async_httpx_client().request(
        **kwargs
    )

    return _build_response(client=client, response=response)

async def asyncio(
    key: str,
    *,
    client: Union[AuthenticatedClient, Client],
    limit: Union[Unset, int] = 100,
    code: Union[None, Unset, str] = UNSET,
    include_derivative: Union[Unset, bool] = False,

) -> Optional[Union[Insiders, Problem]]:
    """ Insiders

    Args:
        key (str):
        limit (Union[Unset, int]):  Default: 100.
        code (Union[None, Unset, str]):
        include_derivative (Union[Unset, bool]):  Default: False.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Insiders, Problem]
     """


    return (await asyncio_detailed(
        key=key,
client=client,
limit=limit,
code=code,
include_derivative=include_derivative,

    )).parsed
