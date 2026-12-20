from http import HTTPStatus
from typing import Any, Optional, Union, cast

import httpx

from ...client import AuthenticatedClient, Client
from ...types import Response, UNSET
from ... import errors

from ...models.company_hit import CompanyHit
from ...models.problem import Problem
from ...types import UNSET, Unset
from typing import cast
from typing import Union



def _get_kwargs(
    *,
    q: str,
    limit: Union[Unset, int] = 8,

) -> dict[str, Any]:
    

    

    params: dict[str, Any] = {}

    params["q"] = q

    params["limit"] = limit


    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}


    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/v1/companies/autocomplete",
        "params": params,
    }


    return _kwargs


def _parse_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Optional[Union[Problem, list['CompanyHit']]]:
    if response.status_code == 200:
        response_200 = []
        _response_200 = response.json()
        for response_200_item_data in (_response_200):
            response_200_item = CompanyHit.from_dict(response_200_item_data)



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


def _build_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Response[Union[Problem, list['CompanyHit']]]:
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
    limit: Union[Unset, int] = 8,

) -> Response[Union[Problem, list['CompanyHit']]]:
    """ Autocomplete

     Prefix, trigram and identifier match over names, LEIs and other identifiers.

    Args:
        q (str):
        limit (Union[Unset, int]):  Default: 8.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Problem, list['CompanyHit']]]
     """


    kwargs = _get_kwargs(
        q=q,
limit=limit,

    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)

def sync(
    *,
    client: Union[AuthenticatedClient, Client],
    q: str,
    limit: Union[Unset, int] = 8,

) -> Optional[Union[Problem, list['CompanyHit']]]:
    """ Autocomplete

     Prefix, trigram and identifier match over names, LEIs and other identifiers.

    Args:
        q (str):
        limit (Union[Unset, int]):  Default: 8.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Problem, list['CompanyHit']]
     """


    return sync_detailed(
        client=client,
q=q,
limit=limit,

    ).parsed

async def asyncio_detailed(
    *,
    client: Union[AuthenticatedClient, Client],
    q: str,
    limit: Union[Unset, int] = 8,

) -> Response[Union[Problem, list['CompanyHit']]]:
    """ Autocomplete

     Prefix, trigram and identifier match over names, LEIs and other identifiers.

    Args:
        q (str):
        limit (Union[Unset, int]):  Default: 8.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Problem, list['CompanyHit']]]
     """


    kwargs = _get_kwargs(
        q=q,
limit=limit,

    )

    response = await client.get_async_httpx_client().request(
        **kwargs
    )

    return _build_response(client=client, response=response)

async def asyncio(
    *,
    client: Union[AuthenticatedClient, Client],
    q: str,
    limit: Union[Unset, int] = 8,

) -> Optional[Union[Problem, list['CompanyHit']]]:
    """ Autocomplete

     Prefix, trigram and identifier match over names, LEIs and other identifiers.

    Args:
        q (str):
        limit (Union[Unset, int]):  Default: 8.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Problem, list['CompanyHit']]
     """


    return (await asyncio_detailed(
        client=client,
q=q,
limit=limit,

    )).parsed
