from http import HTTPStatus
from typing import Any, Optional, Union, cast

import httpx

from ...client import AuthenticatedClient, Client
from ...types import Response, UNSET
from ... import errors

from ...models.problem import Problem
from ...models.reg_list import RegList
from ...types import UNSET, Unset
from dateutil.parser import isoparse
from typing import cast
from typing import cast, Union
from typing import Union
import datetime



def _get_kwargs(
    *,
    topic: Union[None, Unset, str] = UNSET,
    source: Union[None, Unset, str] = UNSET,
    jurisdiction: Union[None, Unset, str] = UNSET,
    from_: Union[None, Unset, datetime.date] = UNSET,
    to: Union[None, Unset, datetime.date] = UNSET,
    q: Union[None, Unset, str] = UNSET,
    limit: Union[Unset, int] = 50,
    offset: Union[Unset, int] = 0,

) -> dict[str, Any]:
    

    

    params: dict[str, Any] = {}

    json_topic: Union[None, Unset, str]
    if isinstance(topic, Unset):
        json_topic = UNSET
    else:
        json_topic = topic
    params["topic"] = json_topic

    json_source: Union[None, Unset, str]
    if isinstance(source, Unset):
        json_source = UNSET
    else:
        json_source = source
    params["source"] = json_source

    json_jurisdiction: Union[None, Unset, str]
    if isinstance(jurisdiction, Unset):
        json_jurisdiction = UNSET
    else:
        json_jurisdiction = jurisdiction
    params["jurisdiction"] = json_jurisdiction

    json_from_: Union[None, Unset, str]
    if isinstance(from_, Unset):
        json_from_ = UNSET
    elif isinstance(from_, datetime.date):
        json_from_ = from_.isoformat()
    else:
        json_from_ = from_
    params["from"] = json_from_

    json_to: Union[None, Unset, str]
    if isinstance(to, Unset):
        json_to = UNSET
    elif isinstance(to, datetime.date):
        json_to = to.isoformat()
    else:
        json_to = to
    params["to"] = json_to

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
        "url": "/v1/regulation",
        "params": params,
    }


    return _kwargs


def _parse_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Optional[Union[Problem, RegList]]:
    if response.status_code == 200:
        response_200 = RegList.from_dict(response.json())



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


def _build_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Response[Union[Problem, RegList]]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    *,
    client: Union[AuthenticatedClient, Client],
    topic: Union[None, Unset, str] = UNSET,
    source: Union[None, Unset, str] = UNSET,
    jurisdiction: Union[None, Unset, str] = UNSET,
    from_: Union[None, Unset, datetime.date] = UNSET,
    to: Union[None, Unset, datetime.date] = UNSET,
    q: Union[None, Unset, str] = UNSET,
    limit: Union[Unset, int] = 50,
    offset: Union[Unset, int] = 0,

) -> Response[Union[Problem, RegList]]:
    """ Regulation

     Regulatory publications, newest first, from primary sources (metadata only; follow `url` for the
    document).

    Args:
        topic (Union[None, Unset, str]): topic key(s), comma-separated
        source (Union[None, Unset, str]): source key(s), comma-separated
        jurisdiction (Union[None, Unset, str]): INT, EU, DE, US (comma-separated)
        from_ (Union[None, Unset, datetime.date]):
        to (Union[None, Unset, datetime.date]):
        q (Union[None, Unset, str]):
        limit (Union[Unset, int]):  Default: 50.
        offset (Union[Unset, int]):  Default: 0.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Problem, RegList]]
     """


    kwargs = _get_kwargs(
        topic=topic,
source=source,
jurisdiction=jurisdiction,
from_=from_,
to=to,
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
    client: Union[AuthenticatedClient, Client],
    topic: Union[None, Unset, str] = UNSET,
    source: Union[None, Unset, str] = UNSET,
    jurisdiction: Union[None, Unset, str] = UNSET,
    from_: Union[None, Unset, datetime.date] = UNSET,
    to: Union[None, Unset, datetime.date] = UNSET,
    q: Union[None, Unset, str] = UNSET,
    limit: Union[Unset, int] = 50,
    offset: Union[Unset, int] = 0,

) -> Optional[Union[Problem, RegList]]:
    """ Regulation

     Regulatory publications, newest first, from primary sources (metadata only; follow `url` for the
    document).

    Args:
        topic (Union[None, Unset, str]): topic key(s), comma-separated
        source (Union[None, Unset, str]): source key(s), comma-separated
        jurisdiction (Union[None, Unset, str]): INT, EU, DE, US (comma-separated)
        from_ (Union[None, Unset, datetime.date]):
        to (Union[None, Unset, datetime.date]):
        q (Union[None, Unset, str]):
        limit (Union[Unset, int]):  Default: 50.
        offset (Union[Unset, int]):  Default: 0.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Problem, RegList]
     """


    return sync_detailed(
        client=client,
topic=topic,
source=source,
jurisdiction=jurisdiction,
from_=from_,
to=to,
q=q,
limit=limit,
offset=offset,

    ).parsed

async def asyncio_detailed(
    *,
    client: Union[AuthenticatedClient, Client],
    topic: Union[None, Unset, str] = UNSET,
    source: Union[None, Unset, str] = UNSET,
    jurisdiction: Union[None, Unset, str] = UNSET,
    from_: Union[None, Unset, datetime.date] = UNSET,
    to: Union[None, Unset, datetime.date] = UNSET,
    q: Union[None, Unset, str] = UNSET,
    limit: Union[Unset, int] = 50,
    offset: Union[Unset, int] = 0,

) -> Response[Union[Problem, RegList]]:
    """ Regulation

     Regulatory publications, newest first, from primary sources (metadata only; follow `url` for the
    document).

    Args:
        topic (Union[None, Unset, str]): topic key(s), comma-separated
        source (Union[None, Unset, str]): source key(s), comma-separated
        jurisdiction (Union[None, Unset, str]): INT, EU, DE, US (comma-separated)
        from_ (Union[None, Unset, datetime.date]):
        to (Union[None, Unset, datetime.date]):
        q (Union[None, Unset, str]):
        limit (Union[Unset, int]):  Default: 50.
        offset (Union[Unset, int]):  Default: 0.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Problem, RegList]]
     """


    kwargs = _get_kwargs(
        topic=topic,
source=source,
jurisdiction=jurisdiction,
from_=from_,
to=to,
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
    client: Union[AuthenticatedClient, Client],
    topic: Union[None, Unset, str] = UNSET,
    source: Union[None, Unset, str] = UNSET,
    jurisdiction: Union[None, Unset, str] = UNSET,
    from_: Union[None, Unset, datetime.date] = UNSET,
    to: Union[None, Unset, datetime.date] = UNSET,
    q: Union[None, Unset, str] = UNSET,
    limit: Union[Unset, int] = 50,
    offset: Union[Unset, int] = 0,

) -> Optional[Union[Problem, RegList]]:
    """ Regulation

     Regulatory publications, newest first, from primary sources (metadata only; follow `url` for the
    document).

    Args:
        topic (Union[None, Unset, str]): topic key(s), comma-separated
        source (Union[None, Unset, str]): source key(s), comma-separated
        jurisdiction (Union[None, Unset, str]): INT, EU, DE, US (comma-separated)
        from_ (Union[None, Unset, datetime.date]):
        to (Union[None, Unset, datetime.date]):
        q (Union[None, Unset, str]):
        limit (Union[Unset, int]):  Default: 50.
        offset (Union[Unset, int]):  Default: 0.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Problem, RegList]
     """


    return (await asyncio_detailed(
        client=client,
topic=topic,
source=source,
jurisdiction=jurisdiction,
from_=from_,
to=to,
q=q,
limit=limit,
offset=offset,

    )).parsed
