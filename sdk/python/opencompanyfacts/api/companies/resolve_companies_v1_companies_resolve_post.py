from http import HTTPStatus
from typing import Any, Optional, Union, cast

import httpx

from ...client import AuthenticatedClient, Client
from ...types import Response, UNSET
from ... import errors

from ...models.problem import Problem
from ...models.resolve_request import ResolveRequest
from ...models.resolve_response import ResolveResponse
from typing import cast



def _get_kwargs(
    *,
    body: ResolveRequest,

) -> dict[str, Any]:
    headers: dict[str, Any] = {}


    

    

    _kwargs: dict[str, Any] = {
        "method": "post",
        "url": "/v1/companies/resolve",
    }

    _body = body.to_dict()


    _kwargs["json"] = _body
    headers["Content-Type"] = "application/json"

    _kwargs["headers"] = headers
    return _kwargs


def _parse_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Optional[Union[Problem, ResolveResponse]]:
    if response.status_code == 200:
        response_200 = ResolveResponse.from_dict(response.json())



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


def _build_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Response[Union[Problem, ResolveResponse]]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    *,
    client: Union[AuthenticatedClient, Client],
    body: ResolveRequest,

) -> Response[Union[Problem, ResolveResponse]]:
    """ Resolve Companies

     Map 1-500 identifiers to companies.

    `id_type` auto detects LEI, ISIN, FIGI, CIK (digits), ticker (short upper-case) and otherwise treats
    the value
    as a name. Tickers can be shared by several companies: those rows come back as `ambiguous` with
    candidates
    (pass `mic` to narrow). Names match exactly (case-insensitive) first, then by trigram similarity
    (`score`).

    Args:
        body (ResolveRequest):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Problem, ResolveResponse]]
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
    body: ResolveRequest,

) -> Optional[Union[Problem, ResolveResponse]]:
    """ Resolve Companies

     Map 1-500 identifiers to companies.

    `id_type` auto detects LEI, ISIN, FIGI, CIK (digits), ticker (short upper-case) and otherwise treats
    the value
    as a name. Tickers can be shared by several companies: those rows come back as `ambiguous` with
    candidates
    (pass `mic` to narrow). Names match exactly (case-insensitive) first, then by trigram similarity
    (`score`).

    Args:
        body (ResolveRequest):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Problem, ResolveResponse]
     """


    return sync_detailed(
        client=client,
body=body,

    ).parsed

async def asyncio_detailed(
    *,
    client: Union[AuthenticatedClient, Client],
    body: ResolveRequest,

) -> Response[Union[Problem, ResolveResponse]]:
    """ Resolve Companies

     Map 1-500 identifiers to companies.

    `id_type` auto detects LEI, ISIN, FIGI, CIK (digits), ticker (short upper-case) and otherwise treats
    the value
    as a name. Tickers can be shared by several companies: those rows come back as `ambiguous` with
    candidates
    (pass `mic` to narrow). Names match exactly (case-insensitive) first, then by trigram similarity
    (`score`).

    Args:
        body (ResolveRequest):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Problem, ResolveResponse]]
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
    body: ResolveRequest,

) -> Optional[Union[Problem, ResolveResponse]]:
    """ Resolve Companies

     Map 1-500 identifiers to companies.

    `id_type` auto detects LEI, ISIN, FIGI, CIK (digits), ticker (short upper-case) and otherwise treats
    the value
    as a name. Tickers can be shared by several companies: those rows come back as `ambiguous` with
    candidates
    (pass `mic` to narrow). Names match exactly (case-insensitive) first, then by trigram similarity
    (`score`).

    Args:
        body (ResolveRequest):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Problem, ResolveResponse]
     """


    return (await asyncio_detailed(
        client=client,
body=body,

    )).parsed
