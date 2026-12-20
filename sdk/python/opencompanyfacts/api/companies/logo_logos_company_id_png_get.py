from http import HTTPStatus
from typing import Any, Optional, Union, cast

import httpx

from ...client import AuthenticatedClient, Client
from ...types import Response, UNSET
from ... import errors

from ...models.problem import Problem
from ...types import UNSET, Unset
from typing import cast
from typing import cast, Union
from typing import Union



def _get_kwargs(
    company_id: str,
    *,
    v: Union[None, Unset, str] = UNSET,

) -> dict[str, Any]:
    

    

    params: dict[str, Any] = {}

    json_v: Union[None, Unset, str]
    if isinstance(v, Unset):
        json_v = UNSET
    else:
        json_v = v
    params["v"] = json_v


    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}


    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/logos/{company_id}.png".format(company_id=company_id,),
        "params": params,
    }


    return _kwargs


def _parse_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Optional[Union[Any, Problem]]:
    if response.status_code == 200:
        response_200 = cast(Any, None)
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
    company_id: str,
    *,
    client: Union[AuthenticatedClient, Client],
    v: Union[None, Unset, str] = UNSET,

) -> Response[Union[Any, Problem]]:
    """ Logo

     PNG logo (≤128 px; `@2x.png` for ≤256 px). Licence and attribution are in the company record.

    Args:
        company_id (str):
        v (Union[None, Unset, str]):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Any, Problem]]
     """


    kwargs = _get_kwargs(
        company_id=company_id,
v=v,

    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)

def sync(
    company_id: str,
    *,
    client: Union[AuthenticatedClient, Client],
    v: Union[None, Unset, str] = UNSET,

) -> Optional[Union[Any, Problem]]:
    """ Logo

     PNG logo (≤128 px; `@2x.png` for ≤256 px). Licence and attribution are in the company record.

    Args:
        company_id (str):
        v (Union[None, Unset, str]):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Any, Problem]
     """


    return sync_detailed(
        company_id=company_id,
client=client,
v=v,

    ).parsed

async def asyncio_detailed(
    company_id: str,
    *,
    client: Union[AuthenticatedClient, Client],
    v: Union[None, Unset, str] = UNSET,

) -> Response[Union[Any, Problem]]:
    """ Logo

     PNG logo (≤128 px; `@2x.png` for ≤256 px). Licence and attribution are in the company record.

    Args:
        company_id (str):
        v (Union[None, Unset, str]):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Any, Problem]]
     """


    kwargs = _get_kwargs(
        company_id=company_id,
v=v,

    )

    response = await client.get_async_httpx_client().request(
        **kwargs
    )

    return _build_response(client=client, response=response)

async def asyncio(
    company_id: str,
    *,
    client: Union[AuthenticatedClient, Client],
    v: Union[None, Unset, str] = UNSET,

) -> Optional[Union[Any, Problem]]:
    """ Logo

     PNG logo (≤128 px; `@2x.png` for ≤256 px). Licence and attribution are in the company record.

    Args:
        company_id (str):
        v (Union[None, Unset, str]):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Any, Problem]
     """


    return (await asyncio_detailed(
        company_id=company_id,
client=client,
v=v,

    )).parsed
