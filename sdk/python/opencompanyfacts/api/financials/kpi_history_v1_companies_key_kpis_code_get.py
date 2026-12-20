from http import HTTPStatus
from typing import Any, Optional, Union, cast

import httpx

from ...client import AuthenticatedClient, Client
from ...types import Response, UNSET
from ... import errors

from ...models.kpi_history import KpiHistory
from ...models.problem import Problem
from typing import cast



def _get_kwargs(
    key: str,
    code: str,

) -> dict[str, Any]:
    

    

    

    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/v1/companies/{key}/kpis/{code}".format(key=key,code=code,),
    }


    return _kwargs


def _parse_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Optional[Union[KpiHistory, Problem]]:
    if response.status_code == 200:
        response_200 = KpiHistory.from_dict(response.json())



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


def _build_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Response[Union[KpiHistory, Problem]]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    key: str,
    code: str,
    *,
    client: Union[AuthenticatedClient, Client],

) -> Response[Union[KpiHistory, Problem]]:
    """ Kpi History

     Annual history of one metric (oldest first) with year-over-year change and CAGR over 3, 5 and 10
    years.
    Line items carry their source filing (and PDF page where extracted from a PDF).

    Args:
        key (str):
        code (str):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[KpiHistory, Problem]]
     """


    kwargs = _get_kwargs(
        key=key,
code=code,

    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)

def sync(
    key: str,
    code: str,
    *,
    client: Union[AuthenticatedClient, Client],

) -> Optional[Union[KpiHistory, Problem]]:
    """ Kpi History

     Annual history of one metric (oldest first) with year-over-year change and CAGR over 3, 5 and 10
    years.
    Line items carry their source filing (and PDF page where extracted from a PDF).

    Args:
        key (str):
        code (str):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[KpiHistory, Problem]
     """


    return sync_detailed(
        key=key,
code=code,
client=client,

    ).parsed

async def asyncio_detailed(
    key: str,
    code: str,
    *,
    client: Union[AuthenticatedClient, Client],

) -> Response[Union[KpiHistory, Problem]]:
    """ Kpi History

     Annual history of one metric (oldest first) with year-over-year change and CAGR over 3, 5 and 10
    years.
    Line items carry their source filing (and PDF page where extracted from a PDF).

    Args:
        key (str):
        code (str):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[KpiHistory, Problem]]
     """


    kwargs = _get_kwargs(
        key=key,
code=code,

    )

    response = await client.get_async_httpx_client().request(
        **kwargs
    )

    return _build_response(client=client, response=response)

async def asyncio(
    key: str,
    code: str,
    *,
    client: Union[AuthenticatedClient, Client],

) -> Optional[Union[KpiHistory, Problem]]:
    """ Kpi History

     Annual history of one metric (oldest first) with year-over-year change and CAGR over 3, 5 and 10
    years.
    Line items carry their source filing (and PDF page where extracted from a PDF).

    Args:
        key (str):
        code (str):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[KpiHistory, Problem]
     """


    return (await asyncio_detailed(
        key=key,
code=code,
client=client,

    )).parsed
