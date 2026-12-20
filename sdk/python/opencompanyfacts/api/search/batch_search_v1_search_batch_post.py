from http import HTTPStatus
from typing import Any, Optional, Union, cast

import httpx

from ...client import AuthenticatedClient, Client
from ...types import Response, UNSET
from ... import errors

from ...models.batch_search_request import BatchSearchRequest
from ...models.batch_search_response import BatchSearchResponse
from ...models.problem import Problem
from typing import cast



def _get_kwargs(
    *,
    body: BatchSearchRequest,

) -> dict[str, Any]:
    headers: dict[str, Any] = {}


    

    

    _kwargs: dict[str, Any] = {
        "method": "post",
        "url": "/v1/search/batch",
    }

    _body = body.to_dict()


    _kwargs["json"] = _body
    headers["Content-Type"] = "application/json"

    _kwargs["headers"] = headers
    return _kwargs


def _parse_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Optional[Union[BatchSearchResponse, Problem]]:
    if response.status_code == 200:
        response_200 = BatchSearchResponse.from_dict(response.json())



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


def _build_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Response[Union[BatchSearchResponse, Problem]]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    *,
    client: Union[AuthenticatedClient, Client],
    body: BatchSearchRequest,

) -> Response[Union[BatchSearchResponse, Problem]]:
    """ Batch Search

     Run one query against up to 50 filings and return the best passages of each filing.

    Useful for comparing how several companies (or years) talk about the same topic. Ranking per filing
    is the
    same as /v1/search: full text, vectors, or both fused by reciprocal rank (k=60). Unknown ids come
    back with
    `found: false`; filings without a text version with `has_text: false`.

    Args:
        body (BatchSearchRequest):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[BatchSearchResponse, Problem]]
     """


    kwargs = _get_kwargs(
        body=body,

    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)

def sync(
    *,
    client: Union[AuthenticatedClient, Client],
    body: BatchSearchRequest,

) -> Optional[Union[BatchSearchResponse, Problem]]:
    """ Batch Search

     Run one query against up to 50 filings and return the best passages of each filing.

    Useful for comparing how several companies (or years) talk about the same topic. Ranking per filing
    is the
    same as /v1/search: full text, vectors, or both fused by reciprocal rank (k=60). Unknown ids come
    back with
    `found: false`; filings without a text version with `has_text: false`.

    Args:
        body (BatchSearchRequest):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[BatchSearchResponse, Problem]
     """


    return sync_detailed(
        client=client,
body=body,

    ).parsed

async def asyncio_detailed(
    *,
    client: Union[AuthenticatedClient, Client],
    body: BatchSearchRequest,

) -> Response[Union[BatchSearchResponse, Problem]]:
    """ Batch Search

     Run one query against up to 50 filings and return the best passages of each filing.

    Useful for comparing how several companies (or years) talk about the same topic. Ranking per filing
    is the
    same as /v1/search: full text, vectors, or both fused by reciprocal rank (k=60). Unknown ids come
    back with
    `found: false`; filings without a text version with `has_text: false`.

    Args:
        body (BatchSearchRequest):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[BatchSearchResponse, Problem]]
     """


    kwargs = _get_kwargs(
        body=body,

    )

    response = await client.get_async_httpx_client().request(
        **kwargs
    )

    return _build_response(client=client, response=response)

async def asyncio(
    *,
    client: Union[AuthenticatedClient, Client],
    body: BatchSearchRequest,

) -> Optional[Union[BatchSearchResponse, Problem]]:
    """ Batch Search

     Run one query against up to 50 filings and return the best passages of each filing.

    Useful for comparing how several companies (or years) talk about the same topic. Ranking per filing
    is the
    same as /v1/search: full text, vectors, or both fused by reciprocal rank (k=60). Unknown ids come
    back with
    `found: false`; filings without a text version with `has_text: false`.

    Args:
        body (BatchSearchRequest):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[BatchSearchResponse, Problem]
     """


    return (await asyncio_detailed(
        client=client,
body=body,

    )).parsed
