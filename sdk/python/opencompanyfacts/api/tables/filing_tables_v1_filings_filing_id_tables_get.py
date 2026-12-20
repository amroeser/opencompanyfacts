from http import HTTPStatus
from typing import Any, Optional, Union, cast

import httpx

from ...client import AuthenticatedClient, Client
from ...types import Response, UNSET
from ... import errors

from ...models.doc_table import DocTable
from ...models.problem import Problem
from ...types import UNSET, Unset
from typing import cast
from typing import Union



def _get_kwargs(
    filing_id: str,
    *,
    with_rows: Union[Unset, bool] = True,
    min_quality: Union[Unset, float] = 0.5,
    limit: Union[Unset, int] = 200,

) -> dict[str, Any]:
    

    

    params: dict[str, Any] = {}

    params["with_rows"] = with_rows

    params["min_quality"] = min_quality

    params["limit"] = limit


    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}


    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/v1/filings/{filing_id}/tables".format(filing_id=filing_id,),
        "params": params,
    }


    return _kwargs


def _parse_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Optional[Union[Problem, list['DocTable']]]:
    if response.status_code == 200:
        response_200 = []
        _response_200 = response.json()
        for response_200_item_data in (_response_200):
            response_200_item = DocTable.from_dict(response_200_item_data)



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


def _build_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Response[Union[Problem, list['DocTable']]]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    filing_id: str,
    *,
    client: Union[AuthenticatedClient, Client],
    with_rows: Union[Unset, bool] = True,
    min_quality: Union[Unset, float] = 0.5,
    limit: Union[Unset, int] = 200,

) -> Response[Union[Problem, list['DocTable']]]:
    """ Filing Tables

    Args:
        filing_id (str):
        with_rows (Union[Unset, bool]):  Default: True.
        min_quality (Union[Unset, float]):  Default: 0.5.
        limit (Union[Unset, int]):  Default: 200.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Problem, list['DocTable']]]
     """


    kwargs = _get_kwargs(
        filing_id=filing_id,
with_rows=with_rows,
min_quality=min_quality,
limit=limit,

    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)

def sync(
    filing_id: str,
    *,
    client: Union[AuthenticatedClient, Client],
    with_rows: Union[Unset, bool] = True,
    min_quality: Union[Unset, float] = 0.5,
    limit: Union[Unset, int] = 200,

) -> Optional[Union[Problem, list['DocTable']]]:
    """ Filing Tables

    Args:
        filing_id (str):
        with_rows (Union[Unset, bool]):  Default: True.
        min_quality (Union[Unset, float]):  Default: 0.5.
        limit (Union[Unset, int]):  Default: 200.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Problem, list['DocTable']]
     """


    return sync_detailed(
        filing_id=filing_id,
client=client,
with_rows=with_rows,
min_quality=min_quality,
limit=limit,

    ).parsed

async def asyncio_detailed(
    filing_id: str,
    *,
    client: Union[AuthenticatedClient, Client],
    with_rows: Union[Unset, bool] = True,
    min_quality: Union[Unset, float] = 0.5,
    limit: Union[Unset, int] = 200,

) -> Response[Union[Problem, list['DocTable']]]:
    """ Filing Tables

    Args:
        filing_id (str):
        with_rows (Union[Unset, bool]):  Default: True.
        min_quality (Union[Unset, float]):  Default: 0.5.
        limit (Union[Unset, int]):  Default: 200.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Problem, list['DocTable']]]
     """


    kwargs = _get_kwargs(
        filing_id=filing_id,
with_rows=with_rows,
min_quality=min_quality,
limit=limit,

    )

    response = await client.get_async_httpx_client().request(
        **kwargs
    )

    return _build_response(client=client, response=response)

async def asyncio(
    filing_id: str,
    *,
    client: Union[AuthenticatedClient, Client],
    with_rows: Union[Unset, bool] = True,
    min_quality: Union[Unset, float] = 0.5,
    limit: Union[Unset, int] = 200,

) -> Optional[Union[Problem, list['DocTable']]]:
    """ Filing Tables

    Args:
        filing_id (str):
        with_rows (Union[Unset, bool]):  Default: True.
        min_quality (Union[Unset, float]):  Default: 0.5.
        limit (Union[Unset, int]):  Default: 200.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Problem, list['DocTable']]
     """


    return (await asyncio_detailed(
        filing_id=filing_id,
client=client,
with_rows=with_rows,
min_quality=min_quality,
limit=limit,

    )).parsed
