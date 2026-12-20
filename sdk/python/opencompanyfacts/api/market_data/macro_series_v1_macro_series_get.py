from http import HTTPStatus
from typing import Any, Optional, Union, cast

import httpx

from ...client import AuthenticatedClient, Client
from ...types import Response, UNSET
from ... import errors

from ...models.macro_series import MacroSeries
from ...models.problem import Problem
from ...types import UNSET, Unset
from dateutil.parser import isoparse
from typing import cast
from typing import cast, Union
from typing import Union
import datetime



def _get_kwargs(
    *,
    ids: Union[None, Unset, str] = UNSET,
    start: Union[None, Unset, datetime.date] = UNSET,

) -> dict[str, Any]:
    

    

    params: dict[str, Any] = {}

    json_ids: Union[None, Unset, str]
    if isinstance(ids, Unset):
        json_ids = UNSET
    else:
        json_ids = ids
    params["ids"] = json_ids

    json_start: Union[None, Unset, str]
    if isinstance(start, Unset):
        json_start = UNSET
    elif isinstance(start, datetime.date):
        json_start = start.isoformat()
    else:
        json_start = start
    params["start"] = json_start


    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}


    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/v1/macro/series",
        "params": params,
    }


    return _kwargs


def _parse_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Optional[Union[Problem, list['MacroSeries']]]:
    if response.status_code == 200:
        response_200 = []
        _response_200 = response.json()
        for response_200_item_data in (_response_200):
            response_200_item = MacroSeries.from_dict(response_200_item_data)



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


def _build_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Response[Union[Problem, list['MacroSeries']]]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    *,
    client: Union[AuthenticatedClient, Client],
    ids: Union[None, Unset, str] = UNSET,
    start: Union[None, Unset, datetime.date] = UNSET,

) -> Response[Union[Problem, list['MacroSeries']]]:
    """ Macro Series

     Official macro series (ECB, Eurostat, World Bank, BLS, US Treasury). `ids` comma list; empty = all
    (metadata + data).

    Args:
        ids (Union[None, Unset, str]):
        start (Union[None, Unset, datetime.date]):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Problem, list['MacroSeries']]]
     """


    kwargs = _get_kwargs(
        ids=ids,
start=start,

    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)

def sync(
    *,
    client: Union[AuthenticatedClient, Client],
    ids: Union[None, Unset, str] = UNSET,
    start: Union[None, Unset, datetime.date] = UNSET,

) -> Optional[Union[Problem, list['MacroSeries']]]:
    """ Macro Series

     Official macro series (ECB, Eurostat, World Bank, BLS, US Treasury). `ids` comma list; empty = all
    (metadata + data).

    Args:
        ids (Union[None, Unset, str]):
        start (Union[None, Unset, datetime.date]):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Problem, list['MacroSeries']]
     """


    return sync_detailed(
        client=client,
ids=ids,
start=start,

    ).parsed

async def asyncio_detailed(
    *,
    client: Union[AuthenticatedClient, Client],
    ids: Union[None, Unset, str] = UNSET,
    start: Union[None, Unset, datetime.date] = UNSET,

) -> Response[Union[Problem, list['MacroSeries']]]:
    """ Macro Series

     Official macro series (ECB, Eurostat, World Bank, BLS, US Treasury). `ids` comma list; empty = all
    (metadata + data).

    Args:
        ids (Union[None, Unset, str]):
        start (Union[None, Unset, datetime.date]):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Problem, list['MacroSeries']]]
     """


    kwargs = _get_kwargs(
        ids=ids,
start=start,

    )

    response = await client.get_async_httpx_client().request(
        **kwargs
    )

    return _build_response(client=client, response=response)

async def asyncio(
    *,
    client: Union[AuthenticatedClient, Client],
    ids: Union[None, Unset, str] = UNSET,
    start: Union[None, Unset, datetime.date] = UNSET,

) -> Optional[Union[Problem, list['MacroSeries']]]:
    """ Macro Series

     Official macro series (ECB, Eurostat, World Bank, BLS, US Treasury). `ids` comma list; empty = all
    (metadata + data).

    Args:
        ids (Union[None, Unset, str]):
        start (Union[None, Unset, datetime.date]):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Problem, list['MacroSeries']]
     """


    return (await asyncio_detailed(
        client=client,
ids=ids,
start=start,

    )).parsed
