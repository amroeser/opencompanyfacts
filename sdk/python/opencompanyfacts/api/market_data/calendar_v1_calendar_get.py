from http import HTTPStatus
from typing import Any, Optional, Union, cast

import httpx

from ...client import AuthenticatedClient, Client
from ...types import Response, UNSET
from ... import errors

from ...models.calendar_item import CalendarItem
from ...models.problem import Problem
from ...types import UNSET, Unset
from dateutil.parser import isoparse
from typing import cast
from typing import cast, Union
from typing import Union
import datetime



def _get_kwargs(
    *,
    from_: Union[None, Unset, datetime.date] = UNSET,
    to: Union[None, Unset, datetime.date] = UNSET,
    country: Union[None, Unset, str] = UNSET,
    kind: Union[None, Unset, str] = UNSET,
    company: Union[None, Unset, str] = UNSET,
    limit: Union[Unset, int] = 200,

) -> dict[str, Any]:
    

    

    params: dict[str, Any] = {}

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

    json_country: Union[None, Unset, str]
    if isinstance(country, Unset):
        json_country = UNSET
    else:
        json_country = country
    params["country"] = json_country

    json_kind: Union[None, Unset, str]
    if isinstance(kind, Unset):
        json_kind = UNSET
    else:
        json_kind = kind
    params["kind"] = json_kind

    json_company: Union[None, Unset, str]
    if isinstance(company, Unset):
        json_company = UNSET
    else:
        json_company = company
    params["company"] = json_company

    params["limit"] = limit


    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}


    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/v1/calendar",
        "params": params,
    }


    return _kwargs


def _parse_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Optional[Union[Problem, list['CalendarItem']]]:
    if response.status_code == 200:
        response_200 = []
        _response_200 = response.json()
        for response_200_item_data in (_response_200):
            response_200_item = CalendarItem.from_dict(response_200_item_data)



            response_200.append(response_200_item)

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


def _build_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Response[Union[Problem, list['CalendarItem']]]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    *,
    client: Union[AuthenticatedClient, Client],
    from_: Union[None, Unset, datetime.date] = UNSET,
    to: Union[None, Unset, datetime.date] = UNSET,
    country: Union[None, Unset, str] = UNSET,
    kind: Union[None, Unset, str] = UNSET,
    company: Union[None, Unset, str] = UNSET,
    limit: Union[Unset, int] = 200,

) -> Response[Union[Problem, list['CalendarItem']]]:
    """ Calendar

     Estimated reporting dates (from filing cadence and legal deadlines). Estimates, not announcements.

    Args:
        from_ (Union[None, Unset, datetime.date]):
        to (Union[None, Unset, datetime.date]):
        country (Union[None, Unset, str]):
        kind (Union[None, Unset, str]):
        company (Union[None, Unset, str]):
        limit (Union[Unset, int]):  Default: 200.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Problem, list['CalendarItem']]]
     """


    kwargs = _get_kwargs(
        from_=from_,
to=to,
country=country,
kind=kind,
company=company,
limit=limit,

    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)

def sync(
    *,
    client: Union[AuthenticatedClient, Client],
    from_: Union[None, Unset, datetime.date] = UNSET,
    to: Union[None, Unset, datetime.date] = UNSET,
    country: Union[None, Unset, str] = UNSET,
    kind: Union[None, Unset, str] = UNSET,
    company: Union[None, Unset, str] = UNSET,
    limit: Union[Unset, int] = 200,

) -> Optional[Union[Problem, list['CalendarItem']]]:
    """ Calendar

     Estimated reporting dates (from filing cadence and legal deadlines). Estimates, not announcements.

    Args:
        from_ (Union[None, Unset, datetime.date]):
        to (Union[None, Unset, datetime.date]):
        country (Union[None, Unset, str]):
        kind (Union[None, Unset, str]):
        company (Union[None, Unset, str]):
        limit (Union[Unset, int]):  Default: 200.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Problem, list['CalendarItem']]
     """


    return sync_detailed(
        client=client,
from_=from_,
to=to,
country=country,
kind=kind,
company=company,
limit=limit,

    ).parsed

async def asyncio_detailed(
    *,
    client: Union[AuthenticatedClient, Client],
    from_: Union[None, Unset, datetime.date] = UNSET,
    to: Union[None, Unset, datetime.date] = UNSET,
    country: Union[None, Unset, str] = UNSET,
    kind: Union[None, Unset, str] = UNSET,
    company: Union[None, Unset, str] = UNSET,
    limit: Union[Unset, int] = 200,

) -> Response[Union[Problem, list['CalendarItem']]]:
    """ Calendar

     Estimated reporting dates (from filing cadence and legal deadlines). Estimates, not announcements.

    Args:
        from_ (Union[None, Unset, datetime.date]):
        to (Union[None, Unset, datetime.date]):
        country (Union[None, Unset, str]):
        kind (Union[None, Unset, str]):
        company (Union[None, Unset, str]):
        limit (Union[Unset, int]):  Default: 200.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Problem, list['CalendarItem']]]
     """


    kwargs = _get_kwargs(
        from_=from_,
to=to,
country=country,
kind=kind,
company=company,
limit=limit,

    )

    response = await client.get_async_httpx_client().request(
        **kwargs
    )

    return _build_response(client=client, response=response)

async def asyncio(
    *,
    client: Union[AuthenticatedClient, Client],
    from_: Union[None, Unset, datetime.date] = UNSET,
    to: Union[None, Unset, datetime.date] = UNSET,
    country: Union[None, Unset, str] = UNSET,
    kind: Union[None, Unset, str] = UNSET,
    company: Union[None, Unset, str] = UNSET,
    limit: Union[Unset, int] = 200,

) -> Optional[Union[Problem, list['CalendarItem']]]:
    """ Calendar

     Estimated reporting dates (from filing cadence and legal deadlines). Estimates, not announcements.

    Args:
        from_ (Union[None, Unset, datetime.date]):
        to (Union[None, Unset, datetime.date]):
        country (Union[None, Unset, str]):
        kind (Union[None, Unset, str]):
        company (Union[None, Unset, str]):
        limit (Union[Unset, int]):  Default: 200.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Problem, list['CalendarItem']]
     """


    return (await asyncio_detailed(
        client=client,
from_=from_,
to=to,
country=country,
kind=kind,
company=company,
limit=limit,

    )).parsed
