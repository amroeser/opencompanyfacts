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
    key: str,
    *,
    limit: Union[Unset, int] = 20,
    offset: Union[Unset, int] = 0,
    from_: Union[None, Unset, datetime.date] = UNSET,
    lang: Union[None, Unset, str] = UNSET,

) -> dict[str, Any]:
    

    

    params: dict[str, Any] = {}

    params["limit"] = limit

    params["offset"] = offset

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


    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}


    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/v1/companies/{key}/news".format(key=key,),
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
    key: str,
    *,
    client: Union[AuthenticatedClient, Client],
    limit: Union[Unset, int] = 20,
    offset: Union[Unset, int] = 0,
    from_: Union[None, Unset, datetime.date] = UNSET,
    lang: Union[None, Unset, str] = UNSET,

) -> Response[Union[NewsList, Problem]]:
    """ Company News

     Latest news about one company (newest first). Links point to the original outlet.

    Args:
        key (str):
        limit (Union[Unset, int]):  Default: 20.
        offset (Union[Unset, int]):  Default: 0.
        from_ (Union[None, Unset, datetime.date]):
        lang (Union[None, Unset, str]):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[NewsList, Problem]]
     """


    kwargs = _get_kwargs(
        key=key,
limit=limit,
offset=offset,
from_=from_,
lang=lang,

    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)

def sync(
    key: str,
    *,
    client: Union[AuthenticatedClient, Client],
    limit: Union[Unset, int] = 20,
    offset: Union[Unset, int] = 0,
    from_: Union[None, Unset, datetime.date] = UNSET,
    lang: Union[None, Unset, str] = UNSET,

) -> Optional[Union[NewsList, Problem]]:
    """ Company News

     Latest news about one company (newest first). Links point to the original outlet.

    Args:
        key (str):
        limit (Union[Unset, int]):  Default: 20.
        offset (Union[Unset, int]):  Default: 0.
        from_ (Union[None, Unset, datetime.date]):
        lang (Union[None, Unset, str]):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[NewsList, Problem]
     """


    return sync_detailed(
        key=key,
client=client,
limit=limit,
offset=offset,
from_=from_,
lang=lang,

    ).parsed

async def asyncio_detailed(
    key: str,
    *,
    client: Union[AuthenticatedClient, Client],
    limit: Union[Unset, int] = 20,
    offset: Union[Unset, int] = 0,
    from_: Union[None, Unset, datetime.date] = UNSET,
    lang: Union[None, Unset, str] = UNSET,

) -> Response[Union[NewsList, Problem]]:
    """ Company News

     Latest news about one company (newest first). Links point to the original outlet.

    Args:
        key (str):
        limit (Union[Unset, int]):  Default: 20.
        offset (Union[Unset, int]):  Default: 0.
        from_ (Union[None, Unset, datetime.date]):
        lang (Union[None, Unset, str]):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[NewsList, Problem]]
     """


    kwargs = _get_kwargs(
        key=key,
limit=limit,
offset=offset,
from_=from_,
lang=lang,

    )

    response = await client.get_async_httpx_client().request(
        **kwargs
    )

    return _build_response(client=client, response=response)

async def asyncio(
    key: str,
    *,
    client: Union[AuthenticatedClient, Client],
    limit: Union[Unset, int] = 20,
    offset: Union[Unset, int] = 0,
    from_: Union[None, Unset, datetime.date] = UNSET,
    lang: Union[None, Unset, str] = UNSET,

) -> Optional[Union[NewsList, Problem]]:
    """ Company News

     Latest news about one company (newest first). Links point to the original outlet.

    Args:
        key (str):
        limit (Union[Unset, int]):  Default: 20.
        offset (Union[Unset, int]):  Default: 0.
        from_ (Union[None, Unset, datetime.date]):
        lang (Union[None, Unset, str]):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[NewsList, Problem]
     """


    return (await asyncio_detailed(
        key=key,
client=client,
limit=limit,
offset=offset,
from_=from_,
lang=lang,

    )).parsed
