from http import HTTPStatus
from typing import Any, Optional, Union, cast

import httpx

from ...client import AuthenticatedClient, Client
from ...types import Response, UNSET
from ... import errors

from ...models.index_levels import IndexLevels
from ...models.problem import Problem
from ...types import UNSET, Unset
from dateutil.parser import isoparse
from typing import cast
from typing import cast, Union
from typing import Union
import datetime



def _get_kwargs(
    code: str,
    *,
    from_: Union[None, Unset, datetime.date] = UNSET,
    to: Union[None, Unset, datetime.date] = UNSET,
    interval: Union[Unset, str] = 'auto',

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

    params["interval"] = interval


    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}


    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/v1/indices/{code}/levels".format(code=code,),
        "params": params,
    }


    return _kwargs


def _parse_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Optional[Union[IndexLevels, Problem]]:
    if response.status_code == 200:
        response_200 = IndexLevels.from_dict(response.json())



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


def _build_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Response[Union[IndexLevels, Problem]]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    code: str,
    *,
    client: Union[AuthenticatedClient, Client],
    from_: Union[None, Unset, datetime.date] = UNSET,
    to: Union[None, Unset, datetime.date] = UNSET,
    interval: Union[Unset, str] = 'auto',

) -> Response[Union[IndexLevels, Problem]]:
    """ Index Levels

     Daily index levels from the opt-in price provider (shown, never exported). `auto` thins long ranges
    to weekly (over 2 years) or monthly (over 10 years) closes.

    Args:
        code (str):
        from_ (Union[None, Unset, datetime.date]):
        to (Union[None, Unset, datetime.date]):
        interval (Union[Unset, str]):  Default: 'auto'.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[IndexLevels, Problem]]
     """


    kwargs = _get_kwargs(
        code=code,
from_=from_,
to=to,
interval=interval,

    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)

def sync(
    code: str,
    *,
    client: Union[AuthenticatedClient, Client],
    from_: Union[None, Unset, datetime.date] = UNSET,
    to: Union[None, Unset, datetime.date] = UNSET,
    interval: Union[Unset, str] = 'auto',

) -> Optional[Union[IndexLevels, Problem]]:
    """ Index Levels

     Daily index levels from the opt-in price provider (shown, never exported). `auto` thins long ranges
    to weekly (over 2 years) or monthly (over 10 years) closes.

    Args:
        code (str):
        from_ (Union[None, Unset, datetime.date]):
        to (Union[None, Unset, datetime.date]):
        interval (Union[Unset, str]):  Default: 'auto'.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[IndexLevels, Problem]
     """


    return sync_detailed(
        code=code,
client=client,
from_=from_,
to=to,
interval=interval,

    ).parsed

async def asyncio_detailed(
    code: str,
    *,
    client: Union[AuthenticatedClient, Client],
    from_: Union[None, Unset, datetime.date] = UNSET,
    to: Union[None, Unset, datetime.date] = UNSET,
    interval: Union[Unset, str] = 'auto',

) -> Response[Union[IndexLevels, Problem]]:
    """ Index Levels

     Daily index levels from the opt-in price provider (shown, never exported). `auto` thins long ranges
    to weekly (over 2 years) or monthly (over 10 years) closes.

    Args:
        code (str):
        from_ (Union[None, Unset, datetime.date]):
        to (Union[None, Unset, datetime.date]):
        interval (Union[Unset, str]):  Default: 'auto'.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[IndexLevels, Problem]]
     """


    kwargs = _get_kwargs(
        code=code,
from_=from_,
to=to,
interval=interval,

    )

    response = await client.get_async_httpx_client().request(
        **kwargs
    )

    return _build_response(client=client, response=response)

async def asyncio(
    code: str,
    *,
    client: Union[AuthenticatedClient, Client],
    from_: Union[None, Unset, datetime.date] = UNSET,
    to: Union[None, Unset, datetime.date] = UNSET,
    interval: Union[Unset, str] = 'auto',

) -> Optional[Union[IndexLevels, Problem]]:
    """ Index Levels

     Daily index levels from the opt-in price provider (shown, never exported). `auto` thins long ranges
    to weekly (over 2 years) or monthly (over 10 years) closes.

    Args:
        code (str):
        from_ (Union[None, Unset, datetime.date]):
        to (Union[None, Unset, datetime.date]):
        interval (Union[Unset, str]):  Default: 'auto'.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[IndexLevels, Problem]
     """


    return (await asyncio_detailed(
        code=code,
client=client,
from_=from_,
to=to,
interval=interval,

    )).parsed
