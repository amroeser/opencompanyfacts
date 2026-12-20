from http import HTTPStatus
from typing import Any, Optional, Union, cast

import httpx

from ...client import AuthenticatedClient, Client
from ...types import Response, UNSET
from ... import errors

from ...models.key_list import KeyList
from ...models.list_keys_v1_admin_keys_get_status import ListKeysV1AdminKeysGetStatus
from ...models.problem import Problem
from ...types import UNSET, Unset
from typing import cast
from typing import cast, Union
from typing import Union



def _get_kwargs(
    *,
    status: Union[Unset, ListKeysV1AdminKeysGetStatus] = ListKeysV1AdminKeysGetStatus.ACTIVE,
    q: Union[None, Unset, str] = UNSET,
    limit: Union[Unset, int] = 100,
    offset: Union[Unset, int] = 0,

) -> dict[str, Any]:
    

    

    params: dict[str, Any] = {}

    json_status: Union[Unset, str] = UNSET
    if not isinstance(status, Unset):
        json_status = status.value

    params["status"] = json_status

    json_q: Union[None, Unset, str]
    if isinstance(q, Unset):
        json_q = UNSET
    else:
        json_q = q
    params["q"] = json_q

    params["limit"] = limit

    params["offset"] = offset


    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}


    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/v1/admin/keys",
        "params": params,
    }


    return _kwargs


def _parse_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Optional[Union[KeyList, Problem]]:
    if response.status_code == 200:
        response_200 = KeyList.from_dict(response.json())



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


def _build_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Response[Union[KeyList, Problem]]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    *,
    client: AuthenticatedClient,
    status: Union[Unset, ListKeysV1AdminKeysGetStatus] = ListKeysV1AdminKeysGetStatus.ACTIVE,
    q: Union[None, Unset, str] = UNSET,
    limit: Union[Unset, int] = 100,
    offset: Union[Unset, int] = 0,

) -> Response[Union[KeyList, Problem]]:
    """ List API keys

    Args:
        status (Union[Unset, ListKeysV1AdminKeysGetStatus]):  Default:
            ListKeysV1AdminKeysGetStatus.ACTIVE.
        q (Union[None, Unset, str]):
        limit (Union[Unset, int]):  Default: 100.
        offset (Union[Unset, int]):  Default: 0.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[KeyList, Problem]]
     """


    kwargs = _get_kwargs(
        status=status,
q=q,
limit=limit,
offset=offset,

    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)

def sync(
    *,
    client: AuthenticatedClient,
    status: Union[Unset, ListKeysV1AdminKeysGetStatus] = ListKeysV1AdminKeysGetStatus.ACTIVE,
    q: Union[None, Unset, str] = UNSET,
    limit: Union[Unset, int] = 100,
    offset: Union[Unset, int] = 0,

) -> Optional[Union[KeyList, Problem]]:
    """ List API keys

    Args:
        status (Union[Unset, ListKeysV1AdminKeysGetStatus]):  Default:
            ListKeysV1AdminKeysGetStatus.ACTIVE.
        q (Union[None, Unset, str]):
        limit (Union[Unset, int]):  Default: 100.
        offset (Union[Unset, int]):  Default: 0.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[KeyList, Problem]
     """


    return sync_detailed(
        client=client,
status=status,
q=q,
limit=limit,
offset=offset,

    ).parsed

async def asyncio_detailed(
    *,
    client: AuthenticatedClient,
    status: Union[Unset, ListKeysV1AdminKeysGetStatus] = ListKeysV1AdminKeysGetStatus.ACTIVE,
    q: Union[None, Unset, str] = UNSET,
    limit: Union[Unset, int] = 100,
    offset: Union[Unset, int] = 0,

) -> Response[Union[KeyList, Problem]]:
    """ List API keys

    Args:
        status (Union[Unset, ListKeysV1AdminKeysGetStatus]):  Default:
            ListKeysV1AdminKeysGetStatus.ACTIVE.
        q (Union[None, Unset, str]):
        limit (Union[Unset, int]):  Default: 100.
        offset (Union[Unset, int]):  Default: 0.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[KeyList, Problem]]
     """


    kwargs = _get_kwargs(
        status=status,
q=q,
limit=limit,
offset=offset,

    )

    response = await client.get_async_httpx_client().request(
        **kwargs
    )

    return _build_response(client=client, response=response)

async def asyncio(
    *,
    client: AuthenticatedClient,
    status: Union[Unset, ListKeysV1AdminKeysGetStatus] = ListKeysV1AdminKeysGetStatus.ACTIVE,
    q: Union[None, Unset, str] = UNSET,
    limit: Union[Unset, int] = 100,
    offset: Union[Unset, int] = 0,

) -> Optional[Union[KeyList, Problem]]:
    """ List API keys

    Args:
        status (Union[Unset, ListKeysV1AdminKeysGetStatus]):  Default:
            ListKeysV1AdminKeysGetStatus.ACTIVE.
        q (Union[None, Unset, str]):
        limit (Union[Unset, int]):  Default: 100.
        offset (Union[Unset, int]):  Default: 0.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[KeyList, Problem]
     """


    return (await asyncio_detailed(
        client=client,
status=status,
q=q,
limit=limit,
offset=offset,

    )).parsed
