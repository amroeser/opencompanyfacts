from http import HTTPStatus
from typing import Any, Optional, Union, cast

import httpx

from ...client import AuthenticatedClient, Client
from ...types import Response, UNSET
from ... import errors

from ...models.original_info import OriginalInfo
from ...models.problem import Problem
from typing import cast



def _get_kwargs(
    filing_id: str,

) -> dict[str, Any]:
    

    

    

    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/v1/filings/{filing_id}/original".format(filing_id=filing_id,),
    }


    return _kwargs


def _parse_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Optional[Union[OriginalInfo, Problem]]:
    if response.status_code == 200:
        response_200 = OriginalInfo.from_dict(response.json())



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


def _build_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Response[Union[OriginalInfo, Problem]]:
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

) -> Response[Union[OriginalInfo, Problem]]:
    """ Filing Original

     The sandboxed original: a URL on the separate sandbox origin, or why it cannot be shown inline.

    Args:
        filing_id (str):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[OriginalInfo, Problem]]
     """


    kwargs = _get_kwargs(
        filing_id=filing_id,

    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)

def sync(
    filing_id: str,
    *,
    client: Union[AuthenticatedClient, Client],

) -> Optional[Union[OriginalInfo, Problem]]:
    """ Filing Original

     The sandboxed original: a URL on the separate sandbox origin, or why it cannot be shown inline.

    Args:
        filing_id (str):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[OriginalInfo, Problem]
     """


    return sync_detailed(
        filing_id=filing_id,
client=client,

    ).parsed

async def asyncio_detailed(
    filing_id: str,
    *,
    client: Union[AuthenticatedClient, Client],

) -> Response[Union[OriginalInfo, Problem]]:
    """ Filing Original

     The sandboxed original: a URL on the separate sandbox origin, or why it cannot be shown inline.

    Args:
        filing_id (str):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[OriginalInfo, Problem]]
     """


    kwargs = _get_kwargs(
        filing_id=filing_id,

    )

    response = await client.get_async_httpx_client().request(
        **kwargs
    )

    return _build_response(client=client, response=response)

async def asyncio(
    filing_id: str,
    *,
    client: Union[AuthenticatedClient, Client],

) -> Optional[Union[OriginalInfo, Problem]]:
    """ Filing Original

     The sandboxed original: a URL on the separate sandbox origin, or why it cannot be shown inline.

    Args:
        filing_id (str):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[OriginalInfo, Problem]
     """


    return (await asyncio_detailed(
        filing_id=filing_id,
client=client,

    )).parsed
