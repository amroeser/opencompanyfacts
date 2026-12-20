from http import HTTPStatus
from typing import Any, Optional, Union, cast

import httpx

from ...client import AuthenticatedClient, Client
from ...types import Response, UNSET
from ... import errors

from ...models.problem import Problem
from ...models.table_hit import TableHit
from ...types import UNSET, Unset
from typing import cast
from typing import cast, Union
from typing import Union



def _get_kwargs(
    *,
    q: str,
    company: Union[None, Unset, str] = UNSET,
    year: Union[None, Unset, int] = UNSET,
    k: Union[Unset, int] = 20,

) -> dict[str, Any]:
    

    

    params: dict[str, Any] = {}

    params["q"] = q

    json_company: Union[None, Unset, str]
    if isinstance(company, Unset):
        json_company = UNSET
    else:
        json_company = company
    params["company"] = json_company

    json_year: Union[None, Unset, int]
    if isinstance(year, Unset):
        json_year = UNSET
    else:
        json_year = year
    params["year"] = json_year

    params["k"] = k


    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}


    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/v1/tables/search",
        "params": params,
    }


    return _kwargs


def _parse_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Optional[Union[Problem, list['TableHit']]]:
    if response.status_code == 200:
        response_200 = []
        _response_200 = response.json()
        for response_200_item_data in (_response_200):
            response_200_item = TableHit.from_dict(response_200_item_data)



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


def _build_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Response[Union[Problem, list['TableHit']]]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    *,
    client: Union[AuthenticatedClient, Client],
    q: str,
    company: Union[None, Unset, str] = UNSET,
    year: Union[None, Unset, int] = UNSET,
    k: Union[Unset, int] = 20,

) -> Response[Union[Problem, list['TableHit']]]:
    """ Search Tables

    Args:
        q (str):
        company (Union[None, Unset, str]):
        year (Union[None, Unset, int]):
        k (Union[Unset, int]):  Default: 20.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Problem, list['TableHit']]]
     """


    kwargs = _get_kwargs(
        q=q,
company=company,
year=year,
k=k,

    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)

def sync(
    *,
    client: Union[AuthenticatedClient, Client],
    q: str,
    company: Union[None, Unset, str] = UNSET,
    year: Union[None, Unset, int] = UNSET,
    k: Union[Unset, int] = 20,

) -> Optional[Union[Problem, list['TableHit']]]:
    """ Search Tables

    Args:
        q (str):
        company (Union[None, Unset, str]):
        year (Union[None, Unset, int]):
        k (Union[Unset, int]):  Default: 20.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Problem, list['TableHit']]
     """


    return sync_detailed(
        client=client,
q=q,
company=company,
year=year,
k=k,

    ).parsed

async def asyncio_detailed(
    *,
    client: Union[AuthenticatedClient, Client],
    q: str,
    company: Union[None, Unset, str] = UNSET,
    year: Union[None, Unset, int] = UNSET,
    k: Union[Unset, int] = 20,

) -> Response[Union[Problem, list['TableHit']]]:
    """ Search Tables

    Args:
        q (str):
        company (Union[None, Unset, str]):
        year (Union[None, Unset, int]):
        k (Union[Unset, int]):  Default: 20.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Problem, list['TableHit']]]
     """


    kwargs = _get_kwargs(
        q=q,
company=company,
year=year,
k=k,

    )

    response = await client.get_async_httpx_client().request(
        **kwargs
    )

    return _build_response(client=client, response=response)

async def asyncio(
    *,
    client: Union[AuthenticatedClient, Client],
    q: str,
    company: Union[None, Unset, str] = UNSET,
    year: Union[None, Unset, int] = UNSET,
    k: Union[Unset, int] = 20,

) -> Optional[Union[Problem, list['TableHit']]]:
    """ Search Tables

    Args:
        q (str):
        company (Union[None, Unset, str]):
        year (Union[None, Unset, int]):
        k (Union[Unset, int]):  Default: 20.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Problem, list['TableHit']]
     """


    return (await asyncio_detailed(
        client=client,
q=q,
company=company,
year=year,
k=k,

    )).parsed
