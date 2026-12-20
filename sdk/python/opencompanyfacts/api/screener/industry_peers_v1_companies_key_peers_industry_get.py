from http import HTTPStatus
from typing import Any, Optional, Union, cast

import httpx

from ...client import AuthenticatedClient, Client
from ...types import Response, UNSET
from ... import errors

from ...models.peer_result import PeerResult
from ...models.problem import Problem
from ...types import UNSET, Unset
from typing import cast
from typing import Union



def _get_kwargs(
    key: str,
    *,
    basis: Union[Unset, str] = 'auto',
    limit: Union[Unset, int] = 20,

) -> dict[str, Any]:
    

    

    params: dict[str, Any] = {}

    params["basis"] = basis

    params["limit"] = limit


    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}


    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/v1/companies/{key}/peers/industry".format(key=key,),
        "params": params,
    }


    return _kwargs


def _parse_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Optional[Union[PeerResult, Problem]]:
    if response.status_code == 200:
        response_200 = PeerResult.from_dict(response.json())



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


def _build_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Response[Union[PeerResult, Problem]]:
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
    basis: Union[Unset, str] = 'auto',
    limit: Union[Unset, int] = 20,

) -> Response[Union[PeerResult, Problem]]:
    """ Industry Peers

     Peers by industry: same SIC 2-digit group (US filers), else the same industry label (Wikidata), else
    the same country. Companies with standardised figures first; the company itself is included for
    comparison.

    Args:
        key (str):
        basis (Union[Unset, str]):  Default: 'auto'.
        limit (Union[Unset, int]):  Default: 20.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[PeerResult, Problem]]
     """


    kwargs = _get_kwargs(
        key=key,
basis=basis,
limit=limit,

    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)

def sync(
    key: str,
    *,
    client: Union[AuthenticatedClient, Client],
    basis: Union[Unset, str] = 'auto',
    limit: Union[Unset, int] = 20,

) -> Optional[Union[PeerResult, Problem]]:
    """ Industry Peers

     Peers by industry: same SIC 2-digit group (US filers), else the same industry label (Wikidata), else
    the same country. Companies with standardised figures first; the company itself is included for
    comparison.

    Args:
        key (str):
        basis (Union[Unset, str]):  Default: 'auto'.
        limit (Union[Unset, int]):  Default: 20.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[PeerResult, Problem]
     """


    return sync_detailed(
        key=key,
client=client,
basis=basis,
limit=limit,

    ).parsed

async def asyncio_detailed(
    key: str,
    *,
    client: Union[AuthenticatedClient, Client],
    basis: Union[Unset, str] = 'auto',
    limit: Union[Unset, int] = 20,

) -> Response[Union[PeerResult, Problem]]:
    """ Industry Peers

     Peers by industry: same SIC 2-digit group (US filers), else the same industry label (Wikidata), else
    the same country. Companies with standardised figures first; the company itself is included for
    comparison.

    Args:
        key (str):
        basis (Union[Unset, str]):  Default: 'auto'.
        limit (Union[Unset, int]):  Default: 20.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[PeerResult, Problem]]
     """


    kwargs = _get_kwargs(
        key=key,
basis=basis,
limit=limit,

    )

    response = await client.get_async_httpx_client().request(
        **kwargs
    )

    return _build_response(client=client, response=response)

async def asyncio(
    key: str,
    *,
    client: Union[AuthenticatedClient, Client],
    basis: Union[Unset, str] = 'auto',
    limit: Union[Unset, int] = 20,

) -> Optional[Union[PeerResult, Problem]]:
    """ Industry Peers

     Peers by industry: same SIC 2-digit group (US filers), else the same industry label (Wikidata), else
    the same country. Companies with standardised figures first; the company itself is included for
    comparison.

    Args:
        key (str):
        basis (Union[Unset, str]):  Default: 'auto'.
        limit (Union[Unset, int]):  Default: 20.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[PeerResult, Problem]
     """


    return (await asyncio_detailed(
        key=key,
client=client,
basis=basis,
limit=limit,

    )).parsed
