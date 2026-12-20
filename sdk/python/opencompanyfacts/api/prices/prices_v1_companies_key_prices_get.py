from http import HTTPStatus
from typing import Any, Optional, Union, cast

import httpx

from ...client import AuthenticatedClient, Client
from ...types import Response, UNSET
from ... import errors

from ...models.prices import Prices
from ...models.problem import Problem
from ...types import UNSET, Unset
from typing import cast
from typing import cast, Union
from typing import Union



def _get_kwargs(
    key: str,
    *,
    from_: Union[None, Unset, str] = UNSET,
    to: Union[None, Unset, str] = UNSET,
    interval: Union[Unset, str] = '1d',

) -> dict[str, Any]:
    

    

    params: dict[str, Any] = {}

    json_from_: Union[None, Unset, str]
    if isinstance(from_, Unset):
        json_from_ = UNSET
    else:
        json_from_ = from_
    params["from"] = json_from_

    json_to: Union[None, Unset, str]
    if isinstance(to, Unset):
        json_to = UNSET
    else:
        json_to = to
    params["to"] = json_to

    params["interval"] = interval


    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}


    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/v1/companies/{key}/prices".format(key=key,),
        "params": params,
    }


    return _kwargs


def _parse_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Optional[Union[Prices, Problem]]:
    if response.status_code == 200:
        response_200 = Prices.from_dict(response.json())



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


def _build_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Response[Union[Prices, Problem]]:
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
    from_: Union[None, Unset, str] = UNSET,
    to: Union[None, Unset, str] = UNSET,
    interval: Union[Unset, str] = '1d',

) -> Response[Union[Prices, Problem]]:
    """ Prices

     Daily (or weekly: last close of each ISO week) bars. 404 when no provider data exist for the
    company.

    Args:
        key (str):
        from_ (Union[None, Unset, str]):
        to (Union[None, Unset, str]):
        interval (Union[Unset, str]):  Default: '1d'.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Prices, Problem]]
     """


    kwargs = _get_kwargs(
        key=key,
from_=from_,
to=to,
interval=interval,

    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)

def sync(
    key: str,
    *,
    client: Union[AuthenticatedClient, Client],
    from_: Union[None, Unset, str] = UNSET,
    to: Union[None, Unset, str] = UNSET,
    interval: Union[Unset, str] = '1d',

) -> Optional[Union[Prices, Problem]]:
    """ Prices

     Daily (or weekly: last close of each ISO week) bars. 404 when no provider data exist for the
    company.

    Args:
        key (str):
        from_ (Union[None, Unset, str]):
        to (Union[None, Unset, str]):
        interval (Union[Unset, str]):  Default: '1d'.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Prices, Problem]
     """


    return sync_detailed(
        key=key,
client=client,
from_=from_,
to=to,
interval=interval,

    ).parsed

async def asyncio_detailed(
    key: str,
    *,
    client: Union[AuthenticatedClient, Client],
    from_: Union[None, Unset, str] = UNSET,
    to: Union[None, Unset, str] = UNSET,
    interval: Union[Unset, str] = '1d',

) -> Response[Union[Prices, Problem]]:
    """ Prices

     Daily (or weekly: last close of each ISO week) bars. 404 when no provider data exist for the
    company.

    Args:
        key (str):
        from_ (Union[None, Unset, str]):
        to (Union[None, Unset, str]):
        interval (Union[Unset, str]):  Default: '1d'.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Prices, Problem]]
     """


    kwargs = _get_kwargs(
        key=key,
from_=from_,
to=to,
interval=interval,

    )

    response = await client.get_async_httpx_client().request(
        **kwargs
    )

    return _build_response(client=client, response=response)

async def asyncio(
    key: str,
    *,
    client: Union[AuthenticatedClient, Client],
    from_: Union[None, Unset, str] = UNSET,
    to: Union[None, Unset, str] = UNSET,
    interval: Union[Unset, str] = '1d',

) -> Optional[Union[Prices, Problem]]:
    """ Prices

     Daily (or weekly: last close of each ISO week) bars. 404 when no provider data exist for the
    company.

    Args:
        key (str):
        from_ (Union[None, Unset, str]):
        to (Union[None, Unset, str]):
        interval (Union[Unset, str]):  Default: '1d'.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Prices, Problem]
     """


    return (await asyncio_detailed(
        key=key,
client=client,
from_=from_,
to=to,
interval=interval,

    )).parsed
