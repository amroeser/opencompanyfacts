from http import HTTPStatus
from typing import Any, Optional, Union, cast

import httpx

from ...client import AuthenticatedClient, Client
from ...types import Response, UNSET
from ... import errors

from ...models.fact import Fact
from ...models.problem import Problem
from ...types import UNSET, Unset
from typing import cast
from typing import cast, Union
from typing import Union



def _get_kwargs(
    key: str,
    *,
    concept: Union[None, Unset, str] = UNSET,
    taxonomy: Union[None, Unset, str] = UNSET,
    year: Union[None, Unset, int] = UNSET,
    limit: Union[Unset, int] = 1000,

) -> dict[str, Any]:
    

    

    params: dict[str, Any] = {}

    json_concept: Union[None, Unset, str]
    if isinstance(concept, Unset):
        json_concept = UNSET
    else:
        json_concept = concept
    params["concept"] = json_concept

    json_taxonomy: Union[None, Unset, str]
    if isinstance(taxonomy, Unset):
        json_taxonomy = UNSET
    else:
        json_taxonomy = taxonomy
    params["taxonomy"] = json_taxonomy

    json_year: Union[None, Unset, int]
    if isinstance(year, Unset):
        json_year = UNSET
    else:
        json_year = year
    params["year"] = json_year

    params["limit"] = limit


    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}


    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/v1/companies/{key}/facts".format(key=key,),
        "params": params,
    }


    return _kwargs


def _parse_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Optional[Union[Problem, list['Fact']]]:
    if response.status_code == 200:
        response_200 = []
        _response_200 = response.json()
        for response_200_item_data in (_response_200):
            response_200_item = Fact.from_dict(response_200_item_data)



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


def _build_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Response[Union[Problem, list['Fact']]]:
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
    concept: Union[None, Unset, str] = UNSET,
    taxonomy: Union[None, Unset, str] = UNSET,
    year: Union[None, Unset, int] = UNSET,
    limit: Union[Unset, int] = 1000,

) -> Response[Union[Problem, list['Fact']]]:
    """ Facts

     Raw XBRL facts as filed. `concept` accepts `Revenue` or `ifrs-full:Revenue`.

    Args:
        key (str):
        concept (Union[None, Unset, str]):
        taxonomy (Union[None, Unset, str]):
        year (Union[None, Unset, int]):
        limit (Union[Unset, int]):  Default: 1000.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Problem, list['Fact']]]
     """


    kwargs = _get_kwargs(
        key=key,
concept=concept,
taxonomy=taxonomy,
year=year,
limit=limit,

    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)

def sync(
    key: str,
    *,
    client: Union[AuthenticatedClient, Client],
    concept: Union[None, Unset, str] = UNSET,
    taxonomy: Union[None, Unset, str] = UNSET,
    year: Union[None, Unset, int] = UNSET,
    limit: Union[Unset, int] = 1000,

) -> Optional[Union[Problem, list['Fact']]]:
    """ Facts

     Raw XBRL facts as filed. `concept` accepts `Revenue` or `ifrs-full:Revenue`.

    Args:
        key (str):
        concept (Union[None, Unset, str]):
        taxonomy (Union[None, Unset, str]):
        year (Union[None, Unset, int]):
        limit (Union[Unset, int]):  Default: 1000.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Problem, list['Fact']]
     """


    return sync_detailed(
        key=key,
client=client,
concept=concept,
taxonomy=taxonomy,
year=year,
limit=limit,

    ).parsed

async def asyncio_detailed(
    key: str,
    *,
    client: Union[AuthenticatedClient, Client],
    concept: Union[None, Unset, str] = UNSET,
    taxonomy: Union[None, Unset, str] = UNSET,
    year: Union[None, Unset, int] = UNSET,
    limit: Union[Unset, int] = 1000,

) -> Response[Union[Problem, list['Fact']]]:
    """ Facts

     Raw XBRL facts as filed. `concept` accepts `Revenue` or `ifrs-full:Revenue`.

    Args:
        key (str):
        concept (Union[None, Unset, str]):
        taxonomy (Union[None, Unset, str]):
        year (Union[None, Unset, int]):
        limit (Union[Unset, int]):  Default: 1000.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Problem, list['Fact']]]
     """


    kwargs = _get_kwargs(
        key=key,
concept=concept,
taxonomy=taxonomy,
year=year,
limit=limit,

    )

    response = await client.get_async_httpx_client().request(
        **kwargs
    )

    return _build_response(client=client, response=response)

async def asyncio(
    key: str,
    *,
    client: Union[AuthenticatedClient, Client],
    concept: Union[None, Unset, str] = UNSET,
    taxonomy: Union[None, Unset, str] = UNSET,
    year: Union[None, Unset, int] = UNSET,
    limit: Union[Unset, int] = 1000,

) -> Optional[Union[Problem, list['Fact']]]:
    """ Facts

     Raw XBRL facts as filed. `concept` accepts `Revenue` or `ifrs-full:Revenue`.

    Args:
        key (str):
        concept (Union[None, Unset, str]):
        taxonomy (Union[None, Unset, str]):
        year (Union[None, Unset, int]):
        limit (Union[Unset, int]):  Default: 1000.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Problem, list['Fact']]
     """


    return (await asyncio_detailed(
        key=key,
client=client,
concept=concept,
taxonomy=taxonomy,
year=year,
limit=limit,

    )).parsed
