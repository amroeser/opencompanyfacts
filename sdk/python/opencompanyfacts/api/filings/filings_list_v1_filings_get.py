from http import HTTPStatus
from typing import Any, Optional, Union, cast

import httpx

from ...client import AuthenticatedClient, Client
from ...types import Response, UNSET
from ... import errors

from ...models.filing_list import FilingList
from ...models.problem import Problem
from ...types import UNSET, Unset
from typing import cast
from typing import cast, Union
from typing import Union



def _get_kwargs(
    *,
    country: Union[None, Unset, list[str]] = UNSET,
    type_: Union[None, Unset, list[str]] = UNSET,
    category: Union[None, Unset, list[str]] = UNSET,
    format_: Union[None, Unset, list[str]] = UNSET,
    from_: Union[None, Unset, str] = UNSET,
    to: Union[None, Unset, str] = UNSET,
    company_q: Union[None, Unset, str] = UNSET,
    limit: Union[Unset, int] = 25,
    offset: Union[Unset, int] = 0,
    cursor: Union[None, Unset, str] = UNSET,

) -> dict[str, Any]:
    

    

    params: dict[str, Any] = {}

    json_country: Union[None, Unset, list[str]]
    if isinstance(country, Unset):
        json_country = UNSET
    elif isinstance(country, list):
        json_country = country


    else:
        json_country = country
    params["country"] = json_country

    json_type_: Union[None, Unset, list[str]]
    if isinstance(type_, Unset):
        json_type_ = UNSET
    elif isinstance(type_, list):
        json_type_ = type_


    else:
        json_type_ = type_
    params["type"] = json_type_

    json_category: Union[None, Unset, list[str]]
    if isinstance(category, Unset):
        json_category = UNSET
    elif isinstance(category, list):
        json_category = category


    else:
        json_category = category
    params["category"] = json_category

    json_format_: Union[None, Unset, list[str]]
    if isinstance(format_, Unset):
        json_format_ = UNSET
    elif isinstance(format_, list):
        json_format_ = format_


    else:
        json_format_ = format_
    params["format"] = json_format_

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

    json_company_q: Union[None, Unset, str]
    if isinstance(company_q, Unset):
        json_company_q = UNSET
    else:
        json_company_q = company_q
    params["company_q"] = json_company_q

    params["limit"] = limit

    params["offset"] = offset

    json_cursor: Union[None, Unset, str]
    if isinstance(cursor, Unset):
        json_cursor = UNSET
    else:
        json_cursor = cursor
    params["cursor"] = json_cursor


    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}


    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/v1/filings",
        "params": params,
    }


    return _kwargs


def _parse_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Optional[Union[FilingList, Problem]]:
    if response.status_code == 200:
        response_200 = FilingList.from_dict(response.json())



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


def _build_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Response[Union[FilingList, Problem]]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    *,
    client: Union[AuthenticatedClient, Client],
    country: Union[None, Unset, list[str]] = UNSET,
    type_: Union[None, Unset, list[str]] = UNSET,
    category: Union[None, Unset, list[str]] = UNSET,
    format_: Union[None, Unset, list[str]] = UNSET,
    from_: Union[None, Unset, str] = UNSET,
    to: Union[None, Unset, str] = UNSET,
    company_q: Union[None, Unset, str] = UNSET,
    limit: Union[Unset, int] = 25,
    offset: Union[Unset, int] = 0,
    cursor: Union[None, Unset, str] = UNSET,

) -> Response[Union[FilingList, Problem]]:
    """ Filings List

     All filings, newest first. `country`, `type` (filing type codes), `category` (category keys) and
    `format` (pdf | esef | html) may repeat (?type=AR&type=SR) or be comma-separated.

    Paging: `offset` works as before; `next_cursor` (keyset) stays stable while new filings arrive.

    Args:
        country (Union[None, Unset, list[str]]):
        type_ (Union[None, Unset, list[str]]):
        category (Union[None, Unset, list[str]]):
        format_ (Union[None, Unset, list[str]]):
        from_ (Union[None, Unset, str]):
        to (Union[None, Unset, str]):
        company_q (Union[None, Unset, str]):
        limit (Union[Unset, int]):  Default: 25.
        offset (Union[Unset, int]):  Default: 0.
        cursor (Union[None, Unset, str]): `next_cursor` of the previous page; overrides offset.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[FilingList, Problem]]
     """


    kwargs = _get_kwargs(
        country=country,
type_=type_,
category=category,
format_=format_,
from_=from_,
to=to,
company_q=company_q,
limit=limit,
offset=offset,
cursor=cursor,

    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)

def sync(
    *,
    client: Union[AuthenticatedClient, Client],
    country: Union[None, Unset, list[str]] = UNSET,
    type_: Union[None, Unset, list[str]] = UNSET,
    category: Union[None, Unset, list[str]] = UNSET,
    format_: Union[None, Unset, list[str]] = UNSET,
    from_: Union[None, Unset, str] = UNSET,
    to: Union[None, Unset, str] = UNSET,
    company_q: Union[None, Unset, str] = UNSET,
    limit: Union[Unset, int] = 25,
    offset: Union[Unset, int] = 0,
    cursor: Union[None, Unset, str] = UNSET,

) -> Optional[Union[FilingList, Problem]]:
    """ Filings List

     All filings, newest first. `country`, `type` (filing type codes), `category` (category keys) and
    `format` (pdf | esef | html) may repeat (?type=AR&type=SR) or be comma-separated.

    Paging: `offset` works as before; `next_cursor` (keyset) stays stable while new filings arrive.

    Args:
        country (Union[None, Unset, list[str]]):
        type_ (Union[None, Unset, list[str]]):
        category (Union[None, Unset, list[str]]):
        format_ (Union[None, Unset, list[str]]):
        from_ (Union[None, Unset, str]):
        to (Union[None, Unset, str]):
        company_q (Union[None, Unset, str]):
        limit (Union[Unset, int]):  Default: 25.
        offset (Union[Unset, int]):  Default: 0.
        cursor (Union[None, Unset, str]): `next_cursor` of the previous page; overrides offset.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[FilingList, Problem]
     """


    return sync_detailed(
        client=client,
country=country,
type_=type_,
category=category,
format_=format_,
from_=from_,
to=to,
company_q=company_q,
limit=limit,
offset=offset,
cursor=cursor,

    ).parsed

async def asyncio_detailed(
    *,
    client: Union[AuthenticatedClient, Client],
    country: Union[None, Unset, list[str]] = UNSET,
    type_: Union[None, Unset, list[str]] = UNSET,
    category: Union[None, Unset, list[str]] = UNSET,
    format_: Union[None, Unset, list[str]] = UNSET,
    from_: Union[None, Unset, str] = UNSET,
    to: Union[None, Unset, str] = UNSET,
    company_q: Union[None, Unset, str] = UNSET,
    limit: Union[Unset, int] = 25,
    offset: Union[Unset, int] = 0,
    cursor: Union[None, Unset, str] = UNSET,

) -> Response[Union[FilingList, Problem]]:
    """ Filings List

     All filings, newest first. `country`, `type` (filing type codes), `category` (category keys) and
    `format` (pdf | esef | html) may repeat (?type=AR&type=SR) or be comma-separated.

    Paging: `offset` works as before; `next_cursor` (keyset) stays stable while new filings arrive.

    Args:
        country (Union[None, Unset, list[str]]):
        type_ (Union[None, Unset, list[str]]):
        category (Union[None, Unset, list[str]]):
        format_ (Union[None, Unset, list[str]]):
        from_ (Union[None, Unset, str]):
        to (Union[None, Unset, str]):
        company_q (Union[None, Unset, str]):
        limit (Union[Unset, int]):  Default: 25.
        offset (Union[Unset, int]):  Default: 0.
        cursor (Union[None, Unset, str]): `next_cursor` of the previous page; overrides offset.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[FilingList, Problem]]
     """


    kwargs = _get_kwargs(
        country=country,
type_=type_,
category=category,
format_=format_,
from_=from_,
to=to,
company_q=company_q,
limit=limit,
offset=offset,
cursor=cursor,

    )

    response = await client.get_async_httpx_client().request(
        **kwargs
    )

    return _build_response(client=client, response=response)

async def asyncio(
    *,
    client: Union[AuthenticatedClient, Client],
    country: Union[None, Unset, list[str]] = UNSET,
    type_: Union[None, Unset, list[str]] = UNSET,
    category: Union[None, Unset, list[str]] = UNSET,
    format_: Union[None, Unset, list[str]] = UNSET,
    from_: Union[None, Unset, str] = UNSET,
    to: Union[None, Unset, str] = UNSET,
    company_q: Union[None, Unset, str] = UNSET,
    limit: Union[Unset, int] = 25,
    offset: Union[Unset, int] = 0,
    cursor: Union[None, Unset, str] = UNSET,

) -> Optional[Union[FilingList, Problem]]:
    """ Filings List

     All filings, newest first. `country`, `type` (filing type codes), `category` (category keys) and
    `format` (pdf | esef | html) may repeat (?type=AR&type=SR) or be comma-separated.

    Paging: `offset` works as before; `next_cursor` (keyset) stays stable while new filings arrive.

    Args:
        country (Union[None, Unset, list[str]]):
        type_ (Union[None, Unset, list[str]]):
        category (Union[None, Unset, list[str]]):
        format_ (Union[None, Unset, list[str]]):
        from_ (Union[None, Unset, str]):
        to (Union[None, Unset, str]):
        company_q (Union[None, Unset, str]):
        limit (Union[Unset, int]):  Default: 25.
        offset (Union[Unset, int]):  Default: 0.
        cursor (Union[None, Unset, str]): `next_cursor` of the previous page; overrides offset.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[FilingList, Problem]
     """


    return (await asyncio_detailed(
        client=client,
country=country,
type_=type_,
category=category,
format_=format_,
from_=from_,
to=to,
company_q=company_q,
limit=limit,
offset=offset,
cursor=cursor,

    )).parsed
