from http import HTTPStatus
from typing import Any, Optional, Union, cast

import httpx

from ...client import AuthenticatedClient, Client
from ...types import Response, UNSET
from ... import errors

from ...models.chunk_context import ChunkContext
from ...models.problem import Problem
from ...types import UNSET, Unset
from typing import cast
from typing import Union



def _get_kwargs(
    chunk_id: str,
    *,
    context: Union[Unset, int] = 1,

) -> dict[str, Any]:
    

    

    params: dict[str, Any] = {}

    params["context"] = context


    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}


    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/v1/chunks/{chunk_id}".format(chunk_id=chunk_id,),
        "params": params,
    }


    return _kwargs


def _parse_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Optional[Union[ChunkContext, Problem]]:
    if response.status_code == 200:
        response_200 = ChunkContext.from_dict(response.json())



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


def _build_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Response[Union[ChunkContext, Problem]]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    chunk_id: str,
    *,
    client: Union[AuthenticatedClient, Client],
    context: Union[Unset, int] = 1,

) -> Response[Union[ChunkContext, Problem]]:
    """ Chunk

     One passage plus `context` neighbouring passages on each side (same converted text version).

    Args:
        chunk_id (str):
        context (Union[Unset, int]):  Default: 1.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[ChunkContext, Problem]]
     """


    kwargs = _get_kwargs(
        chunk_id=chunk_id,
context=context,

    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)

def sync(
    chunk_id: str,
    *,
    client: Union[AuthenticatedClient, Client],
    context: Union[Unset, int] = 1,

) -> Optional[Union[ChunkContext, Problem]]:
    """ Chunk

     One passage plus `context` neighbouring passages on each side (same converted text version).

    Args:
        chunk_id (str):
        context (Union[Unset, int]):  Default: 1.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[ChunkContext, Problem]
     """


    return sync_detailed(
        chunk_id=chunk_id,
client=client,
context=context,

    ).parsed

async def asyncio_detailed(
    chunk_id: str,
    *,
    client: Union[AuthenticatedClient, Client],
    context: Union[Unset, int] = 1,

) -> Response[Union[ChunkContext, Problem]]:
    """ Chunk

     One passage plus `context` neighbouring passages on each side (same converted text version).

    Args:
        chunk_id (str):
        context (Union[Unset, int]):  Default: 1.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[ChunkContext, Problem]]
     """


    kwargs = _get_kwargs(
        chunk_id=chunk_id,
context=context,

    )

    response = await client.get_async_httpx_client().request(
        **kwargs
    )

    return _build_response(client=client, response=response)

async def asyncio(
    chunk_id: str,
    *,
    client: Union[AuthenticatedClient, Client],
    context: Union[Unset, int] = 1,

) -> Optional[Union[ChunkContext, Problem]]:
    """ Chunk

     One passage plus `context` neighbouring passages on each side (same converted text version).

    Args:
        chunk_id (str):
        context (Union[Unset, int]):  Default: 1.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[ChunkContext, Problem]
     """


    return (await asyncio_detailed(
        chunk_id=chunk_id,
client=client,
context=context,

    )).parsed
