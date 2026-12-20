from http import HTTPStatus
from typing import Any, Optional, Union, cast

import httpx

from ...client import AuthenticatedClient, Client
from ...types import Response, UNSET
from ... import errors

from ...models.index_companies import IndexCompanies
from ...models.problem import Problem
from ...types import UNSET, Unset
from typing import cast
from typing import cast, Union
from typing import Union



def _get_kwargs(
    code: str,
    *,
    q: Union[None, Unset, str] = UNSET,
    sort: Union[Unset, str] = 'name',
    order: Union[Unset, str] = 'asc',
    limit: Union[Unset, int] = 100,
    offset: Union[Unset, int] = 0,

) -> dict[str, Any]:
    

    

    params: dict[str, Any] = {}

    json_q: Union[None, Unset, str]
    if isinstance(q, Unset):
        json_q = UNSET
    else:
        json_q = q
    params["q"] = json_q

    params["sort"] = sort

    params["order"] = order

    params["limit"] = limit

    params["offset"] = offset


    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}


    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/v1/indices/{code}/companies".format(code=code,),
        "params": params,
    }


    return _kwargs


def _parse_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Optional[Union[IndexCompanies, Problem]]:
    if response.status_code == 200:
        response_200 = IndexCompanies.from_dict(response.json())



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


def _build_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Response[Union[IndexCompanies, Problem]]:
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
    q: Union[None, Unset, str] = UNSET,
    sort: Union[Unset, str] = 'name',
    order: Union[Unset, str] = 'asc',
    limit: Union[Unset, int] = 100,
    offset: Union[Unset, int] = 0,

) -> Response[Union[IndexCompanies, Problem]]:
    """ Index Companies

     Constituents with key fundamentals of their latest fiscal year (amounts in reporting currency).

    Args:
        code (str):
        q (Union[None, Unset, str]):
        sort (Union[Unset, str]):  Default: 'name'.
        order (Union[Unset, str]):  Default: 'asc'.
        limit (Union[Unset, int]):  Default: 100.
        offset (Union[Unset, int]):  Default: 0.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[IndexCompanies, Problem]]
     """


    kwargs = _get_kwargs(
        code=code,
q=q,
sort=sort,
order=order,
limit=limit,
offset=offset,

    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)

def sync(
    code: str,
    *,
    client: Union[AuthenticatedClient, Client],
    q: Union[None, Unset, str] = UNSET,
    sort: Union[Unset, str] = 'name',
    order: Union[Unset, str] = 'asc',
    limit: Union[Unset, int] = 100,
    offset: Union[Unset, int] = 0,

) -> Optional[Union[IndexCompanies, Problem]]:
    """ Index Companies

     Constituents with key fundamentals of their latest fiscal year (amounts in reporting currency).

    Args:
        code (str):
        q (Union[None, Unset, str]):
        sort (Union[Unset, str]):  Default: 'name'.
        order (Union[Unset, str]):  Default: 'asc'.
        limit (Union[Unset, int]):  Default: 100.
        offset (Union[Unset, int]):  Default: 0.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[IndexCompanies, Problem]
     """


    return sync_detailed(
        code=code,
client=client,
q=q,
sort=sort,
order=order,
limit=limit,
offset=offset,

    ).parsed

async def asyncio_detailed(
    code: str,
    *,
    client: Union[AuthenticatedClient, Client],
    q: Union[None, Unset, str] = UNSET,
    sort: Union[Unset, str] = 'name',
    order: Union[Unset, str] = 'asc',
    limit: Union[Unset, int] = 100,
    offset: Union[Unset, int] = 0,

) -> Response[Union[IndexCompanies, Problem]]:
    """ Index Companies

     Constituents with key fundamentals of their latest fiscal year (amounts in reporting currency).

    Args:
        code (str):
        q (Union[None, Unset, str]):
        sort (Union[Unset, str]):  Default: 'name'.
        order (Union[Unset, str]):  Default: 'asc'.
        limit (Union[Unset, int]):  Default: 100.
        offset (Union[Unset, int]):  Default: 0.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[IndexCompanies, Problem]]
     """


    kwargs = _get_kwargs(
        code=code,
q=q,
sort=sort,
order=order,
limit=limit,
offset=offset,

    )

    response = await client.get_async_httpx_client().request(
        **kwargs
    )

    return _build_response(client=client, response=response)

async def asyncio(
    code: str,
    *,
    client: Union[AuthenticatedClient, Client],
    q: Union[None, Unset, str] = UNSET,
    sort: Union[Unset, str] = 'name',
    order: Union[Unset, str] = 'asc',
    limit: Union[Unset, int] = 100,
    offset: Union[Unset, int] = 0,

) -> Optional[Union[IndexCompanies, Problem]]:
    """ Index Companies

     Constituents with key fundamentals of their latest fiscal year (amounts in reporting currency).

    Args:
        code (str):
        q (Union[None, Unset, str]):
        sort (Union[Unset, str]):  Default: 'name'.
        order (Union[Unset, str]):  Default: 'asc'.
        limit (Union[Unset, int]):  Default: 100.
        offset (Union[Unset, int]):  Default: 0.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[IndexCompanies, Problem]
     """


    return (await asyncio_detailed(
        code=code,
client=client,
q=q,
sort=sort,
order=order,
limit=limit,
offset=offset,

    )).parsed
