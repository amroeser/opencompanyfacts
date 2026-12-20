from http import HTTPStatus
from typing import Any, Optional, Union, cast

import httpx

from ...client import AuthenticatedClient, Client
from ...types import Response, UNSET
from ... import errors

from ...models.problem import Problem
from ...types import UNSET, Unset
from dateutil.parser import isoparse
from typing import cast
from typing import cast, Union
from typing import Union
import datetime



def _get_kwargs(
    *,
    region: Union[Unset, str] = 'us',
    freq: Union[Unset, str] = 'monthly',
    from_: Union[None, Unset, datetime.date] = UNSET,
    to: Union[None, Unset, datetime.date] = UNSET,
    limit: Union[Unset, int] = 600,

) -> dict[str, Any]:
    

    

    params: dict[str, Any] = {}

    params["region"] = region

    params["freq"] = freq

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

    params["limit"] = limit


    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}


    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/v1/factors",
        "params": params,
    }


    return _kwargs


def _parse_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Optional[Union[Any, Problem]]:
    if response.status_code == 200:
        response_200 = response.json()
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


def _build_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Response[Union[Any, Problem]]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    *,
    client: Union[AuthenticatedClient, Client],
    region: Union[Unset, str] = 'us',
    freq: Union[Unset, str] = 'monthly',
    from_: Union[None, Unset, datetime.date] = UNSET,
    to: Union[None, Unset, datetime.date] = UNSET,
    limit: Union[Unset, int] = 600,

) -> Response[Union[Any, Problem]]:
    """ Factors

     Fama-French 3 factors + momentum (decimals, e.g. 0.0123 = 1.23 %), newest last.

    Args:
        region (Union[Unset, str]):  Default: 'us'.
        freq (Union[Unset, str]):  Default: 'monthly'.
        from_ (Union[None, Unset, datetime.date]):
        to (Union[None, Unset, datetime.date]):
        limit (Union[Unset, int]):  Default: 600.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Any, Problem]]
     """


    kwargs = _get_kwargs(
        region=region,
freq=freq,
from_=from_,
to=to,
limit=limit,

    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)

def sync(
    *,
    client: Union[AuthenticatedClient, Client],
    region: Union[Unset, str] = 'us',
    freq: Union[Unset, str] = 'monthly',
    from_: Union[None, Unset, datetime.date] = UNSET,
    to: Union[None, Unset, datetime.date] = UNSET,
    limit: Union[Unset, int] = 600,

) -> Optional[Union[Any, Problem]]:
    """ Factors

     Fama-French 3 factors + momentum (decimals, e.g. 0.0123 = 1.23 %), newest last.

    Args:
        region (Union[Unset, str]):  Default: 'us'.
        freq (Union[Unset, str]):  Default: 'monthly'.
        from_ (Union[None, Unset, datetime.date]):
        to (Union[None, Unset, datetime.date]):
        limit (Union[Unset, int]):  Default: 600.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Any, Problem]
     """


    return sync_detailed(
        client=client,
region=region,
freq=freq,
from_=from_,
to=to,
limit=limit,

    ).parsed

async def asyncio_detailed(
    *,
    client: Union[AuthenticatedClient, Client],
    region: Union[Unset, str] = 'us',
    freq: Union[Unset, str] = 'monthly',
    from_: Union[None, Unset, datetime.date] = UNSET,
    to: Union[None, Unset, datetime.date] = UNSET,
    limit: Union[Unset, int] = 600,

) -> Response[Union[Any, Problem]]:
    """ Factors

     Fama-French 3 factors + momentum (decimals, e.g. 0.0123 = 1.23 %), newest last.

    Args:
        region (Union[Unset, str]):  Default: 'us'.
        freq (Union[Unset, str]):  Default: 'monthly'.
        from_ (Union[None, Unset, datetime.date]):
        to (Union[None, Unset, datetime.date]):
        limit (Union[Unset, int]):  Default: 600.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Any, Problem]]
     """


    kwargs = _get_kwargs(
        region=region,
freq=freq,
from_=from_,
to=to,
limit=limit,

    )

    response = await client.get_async_httpx_client().request(
        **kwargs
    )

    return _build_response(client=client, response=response)

async def asyncio(
    *,
    client: Union[AuthenticatedClient, Client],
    region: Union[Unset, str] = 'us',
    freq: Union[Unset, str] = 'monthly',
    from_: Union[None, Unset, datetime.date] = UNSET,
    to: Union[None, Unset, datetime.date] = UNSET,
    limit: Union[Unset, int] = 600,

) -> Optional[Union[Any, Problem]]:
    """ Factors

     Fama-French 3 factors + momentum (decimals, e.g. 0.0123 = 1.23 %), newest last.

    Args:
        region (Union[Unset, str]):  Default: 'us'.
        freq (Union[Unset, str]):  Default: 'monthly'.
        from_ (Union[None, Unset, datetime.date]):
        to (Union[None, Unset, datetime.date]):
        limit (Union[Unset, int]):  Default: 600.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Any, Problem]
     """


    return (await asyncio_detailed(
        client=client,
region=region,
freq=freq,
from_=from_,
to=to,
limit=limit,

    )).parsed
