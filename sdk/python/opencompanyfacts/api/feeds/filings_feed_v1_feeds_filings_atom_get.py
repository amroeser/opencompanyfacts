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
    country: Union[None, Unset, str] = UNSET,
    type_: Union[None, Unset, str] = UNSET,
    limit: Union[Unset, int] = 50,

) -> dict[str, Any]:
    

    

    params: dict[str, Any] = {}

    json_country: Union[None, Unset, str]
    if isinstance(country, Unset):
        json_country = UNSET
    else:
        json_country = country
    params["country"] = json_country

    json_type_: Union[None, Unset, str]
    if isinstance(type_, Unset):
        json_type_ = UNSET
    else:
        json_type_ = type_
    params["type"] = json_type_

    params["limit"] = limit


    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}


    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/v1/feeds/filings.atom",
        "params": params,
    }


    return _kwargs


def _parse_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Optional[Problem]:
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


def _build_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Response[Problem]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    *,
    client: Union[AuthenticatedClient, Client],
    country: Union[None, Unset, str] = UNSET,
    type_: Union[None, Unset, str] = UNSET,
    limit: Union[Unset, int] = 50,

) -> Response[Problem]:
    """ Filings Feed

     Atom feed of new filings, filterable by country (comma-separated ISO codes) and filing type code.

    Args:
        country (Union[None, Unset, str]):
        type_ (Union[None, Unset, str]):
        limit (Union[Unset, int]):  Default: 50.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Problem]
     """


    kwargs = _get_kwargs(
        country=country,
type_=type_,
limit=limit,

    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)

def sync(
    *,
    client: Union[AuthenticatedClient, Client],
    country: Union[None, Unset, str] = UNSET,
    type_: Union[None, Unset, str] = UNSET,
    limit: Union[Unset, int] = 50,

) -> Optional[Problem]:
    """ Filings Feed

     Atom feed of new filings, filterable by country (comma-separated ISO codes) and filing type code.

    Args:
        country (Union[None, Unset, str]):
        type_ (Union[None, Unset, str]):
        limit (Union[Unset, int]):  Default: 50.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Problem
     """


    return sync_detailed(
        client=client,
country=country,
type_=type_,
limit=limit,

    ).parsed

async def asyncio_detailed(
    *,
    client: Union[AuthenticatedClient, Client],
    country: Union[None, Unset, str] = UNSET,
    type_: Union[None, Unset, str] = UNSET,
    limit: Union[Unset, int] = 50,

) -> Response[Problem]:
    """ Filings Feed

     Atom feed of new filings, filterable by country (comma-separated ISO codes) and filing type code.

    Args:
        country (Union[None, Unset, str]):
        type_ (Union[None, Unset, str]):
        limit (Union[Unset, int]):  Default: 50.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Problem]
     """


    kwargs = _get_kwargs(
        country=country,
type_=type_,
limit=limit,

    )

    response = await client.get_async_httpx_client().request(
        **kwargs
    )

    return _build_response(client=client, response=response)

async def asyncio(
    *,
    client: Union[AuthenticatedClient, Client],
    country: Union[None, Unset, str] = UNSET,
    type_: Union[None, Unset, str] = UNSET,
    limit: Union[Unset, int] = 50,

) -> Optional[Problem]:
    """ Filings Feed

     Atom feed of new filings, filterable by country (comma-separated ISO codes) and filing type code.

    Args:
        country (Union[None, Unset, str]):
        type_ (Union[None, Unset, str]):
        limit (Union[Unset, int]):  Default: 50.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Problem
     """


    return (await asyncio_detailed(
        client=client,
country=country,
type_=type_,
limit=limit,

    )).parsed
