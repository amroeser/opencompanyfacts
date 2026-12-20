from http import HTTPStatus
from typing import Any, Optional, Union, cast

import httpx

from ...client import AuthenticatedClient, Client
from ...types import Response, UNSET
from ... import errors

from ...models.line_item import LineItem
from ...models.problem import Problem
from ...types import UNSET, Unset
from typing import cast
from typing import cast, Union
from typing import Union



def _get_kwargs(
    *,
    statement: Union[None, Unset, str] = UNSET,

) -> dict[str, Any]:
    

    

    params: dict[str, Any] = {}

    json_statement: Union[None, Unset, str]
    if isinstance(statement, Unset):
        json_statement = UNSET
    else:
        json_statement = statement
    params["statement"] = json_statement


    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}


    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/v1/line-items",
        "params": params,
    }


    return _kwargs


def _parse_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Optional[Union[Problem, list['LineItem']]]:
    if response.status_code == 200:
        response_200 = []
        _response_200 = response.json()
        for response_200_item_data in (_response_200):
            response_200_item = LineItem.from_dict(response_200_item_data)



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


def _build_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Response[Union[Problem, list['LineItem']]]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    *,
    client: Union[AuthenticatedClient, Client],
    statement: Union[None, Unset, str] = UNSET,

) -> Response[Union[Problem, list['LineItem']]]:
    """ Line Items

     The open standard line items and the XBRL concepts mapped to each (public, versioned).

    Args:
        statement (Union[None, Unset, str]):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Problem, list['LineItem']]]
     """


    kwargs = _get_kwargs(
        statement=statement,

    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)

def sync(
    *,
    client: Union[AuthenticatedClient, Client],
    statement: Union[None, Unset, str] = UNSET,

) -> Optional[Union[Problem, list['LineItem']]]:
    """ Line Items

     The open standard line items and the XBRL concepts mapped to each (public, versioned).

    Args:
        statement (Union[None, Unset, str]):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Problem, list['LineItem']]
     """


    return sync_detailed(
        client=client,
statement=statement,

    ).parsed

async def asyncio_detailed(
    *,
    client: Union[AuthenticatedClient, Client],
    statement: Union[None, Unset, str] = UNSET,

) -> Response[Union[Problem, list['LineItem']]]:
    """ Line Items

     The open standard line items and the XBRL concepts mapped to each (public, versioned).

    Args:
        statement (Union[None, Unset, str]):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Problem, list['LineItem']]]
     """


    kwargs = _get_kwargs(
        statement=statement,

    )

    response = await client.get_async_httpx_client().request(
        **kwargs
    )

    return _build_response(client=client, response=response)

async def asyncio(
    *,
    client: Union[AuthenticatedClient, Client],
    statement: Union[None, Unset, str] = UNSET,

) -> Optional[Union[Problem, list['LineItem']]]:
    """ Line Items

     The open standard line items and the XBRL concepts mapped to each (public, versioned).

    Args:
        statement (Union[None, Unset, str]):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Problem, list['LineItem']]
     """


    return (await asyncio_detailed(
        client=client,
statement=statement,

    )).parsed
