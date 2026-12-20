from http import HTTPStatus
from typing import Any, Optional, Union, cast

import httpx

from ...client import AuthenticatedClient, Client
from ...types import Response, UNSET
from ... import errors

from ...models.news_list import NewsList
from ...models.problem import Problem
from ...types import UNSET, Unset
from dateutil.parser import isoparse
from typing import cast
from typing import cast, Union
from typing import Union
import datetime



def _get_kwargs(
    *,
    company: Union[None, Unset, str] = UNSET,
    q: Union[None, Unset, str] = UNSET,
    from_: Union[None, Unset, datetime.date] = UNSET,
    lang: Union[None, Unset, str] = UNSET,
    limit: Union[Unset, int] = 20,
    offset: Union[Unset, int] = 0,

) -> dict[str, Any]:
    

    

    params: dict[str, Any] = {}

    json_company: Union[None, Unset, str]
    if isinstance(company, Unset):
        json_company = UNSET
    else:
        json_company = company
    params["company"] = json_company

    json_q: Union[None, Unset, str]
    if isinstance(q, Unset):
        json_q = UNSET
    else:
        json_q = q
    params["q"] = json_q

    json_from_: Union[None, Unset, str]
    if isinstance(from_, Unset):
        json_from_ = UNSET
    elif isinstance(from_, datetime.date):
        json_from_ = from_.isoformat()
    else:
        json_from_ = from_
    params["from"] = json_from_

    json_lang: Union[None, Unset, str]
    if isinstance(lang, Unset):
        json_lang = UNSET
    else:
        json_lang = lang
    params["lang"] = json_lang

    params["limit"] = limit

    params["offset"] = offset


    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}


    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/v1/news",
        "params": params,
    }


    return _kwargs


def _parse_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Optional[Union[NewsList, Problem]]:
    if response.status_code == 200:
        response_200 = NewsList.from_dict(response.json())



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


def _build_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Response[Union[NewsList, Problem]]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    *,
    client: Union[AuthenticatedClient, Client],
    company: Union[None, Unset, str] = UNSET,
    q: Union[None, Unset, str] = UNSET,
    from_: Union[None, Unset, datetime.date] = UNSET,
    lang: Union[None, Unset, str] = UNSET,
    limit: Union[Unset, int] = 20,
    offset: Union[Unset, int] = 0,

) -> Response[Union[NewsList, Problem]]:
    """ News

     News across companies, filterable by company (id or slug), headline text, date and language.

    Args:
        company (Union[None, Unset, str]):
        q (Union[None, Unset, str]):
        from_ (Union[None, Unset, datetime.date]):
        lang (Union[None, Unset, str]):
        limit (Union[Unset, int]):  Default: 20.
        offset (Union[Unset, int]):  Default: 0.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[NewsList, Problem]]
     """


    kwargs = _get_kwargs(
        company=company,
q=q,
from_=from_,
lang=lang,
limit=limit,
offset=offset,

    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)

def sync(
    *,
    client: Union[AuthenticatedClient, Client],
    company: Union[None, Unset, str] = UNSET,
    q: Union[None, Unset, str] = UNSET,
    from_: Union[None, Unset, datetime.date] = UNSET,
    lang: Union[None, Unset, str] = UNSET,
    limit: Union[Unset, int] = 20,
    offset: Union[Unset, int] = 0,

) -> Optional[Union[NewsList, Problem]]:
    """ News

     News across companies, filterable by company (id or slug), headline text, date and language.

    Args:
        company (Union[None, Unset, str]):
        q (Union[None, Unset, str]):
        from_ (Union[None, Unset, datetime.date]):
        lang (Union[None, Unset, str]):
        limit (Union[Unset, int]):  Default: 20.
        offset (Union[Unset, int]):  Default: 0.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[NewsList, Problem]
     """


    return sync_detailed(
        client=client,
company=company,
q=q,
from_=from_,
lang=lang,
limit=limit,
offset=offset,

    ).parsed

async def asyncio_detailed(
    *,
    client: Union[AuthenticatedClient, Client],
    company: Union[None, Unset, str] = UNSET,
    q: Union[None, Unset, str] = UNSET,
    from_: Union[None, Unset, datetime.date] = UNSET,
    lang: Union[None, Unset, str] = UNSET,
    limit: Union[Unset, int] = 20,
    offset: Union[Unset, int] = 0,

) -> Response[Union[NewsList, Problem]]:
    """ News

     News across companies, filterable by company (id or slug), headline text, date and language.

    Args:
        company (Union[None, Unset, str]):
        q (Union[None, Unset, str]):
        from_ (Union[None, Unset, datetime.date]):
        lang (Union[None, Unset, str]):
        limit (Union[Unset, int]):  Default: 20.
        offset (Union[Unset, int]):  Default: 0.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[NewsList, Problem]]
     """


    kwargs = _get_kwargs(
        company=company,
q=q,
from_=from_,
lang=lang,
limit=limit,
offset=offset,

    )

    response = await client.get_async_httpx_client().request(
        **kwargs
    )

    return _build_response(client=client, response=response)

async def asyncio(
    *,
    client: Union[AuthenticatedClient, Client],
    company: Union[None, Unset, str] = UNSET,
    q: Union[None, Unset, str] = UNSET,
    from_: Union[None, Unset, datetime.date] = UNSET,
    lang: Union[None, Unset, str] = UNSET,
    limit: Union[Unset, int] = 20,
    offset: Union[Unset, int] = 0,

) -> Optional[Union[NewsList, Problem]]:
    """ News

     News across companies, filterable by company (id or slug), headline text, date and language.

    Args:
        company (Union[None, Unset, str]):
        q (Union[None, Unset, str]):
        from_ (Union[None, Unset, datetime.date]):
        lang (Union[None, Unset, str]):
        limit (Union[Unset, int]):  Default: 20.
        offset (Union[Unset, int]):  Default: 0.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[NewsList, Problem]
     """


    return (await asyncio_detailed(
        client=client,
company=company,
q=q,
from_=from_,
lang=lang,
limit=limit,
offset=offset,

    )).parsed
