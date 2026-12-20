from http import HTTPStatus
from typing import Any, Optional, Union, cast

import httpx

from ...client import AuthenticatedClient, Client
from ...types import Response, UNSET
from ... import errors

from ...models.cashflow_post_v1_companies_key_analysis_cashflow_post_body import CashflowPostV1CompaniesKeyAnalysisCashflowPostBody
from ...models.problem import Problem
from typing import cast



def _get_kwargs(
    key: str,
    *,
    body: CashflowPostV1CompaniesKeyAnalysisCashflowPostBody,

) -> dict[str, Any]:
    headers: dict[str, Any] = {}


    

    

    _kwargs: dict[str, Any] = {
        "method": "post",
        "url": "/v1/companies/{key}/analysis/cashflow".format(key=key,),
    }

    _body = body.to_dict()


    _kwargs["json"] = _body
    headers["Content-Type"] = "application/json"

    _kwargs["headers"] = headers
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
    key: str,
    *,
    client: Union[AuthenticatedClient, Client],
    body: CashflowPostV1CompaniesKeyAnalysisCashflowPostBody,

) -> Response[Union[Any, Problem]]:
    """ Cashflow Post

    Args:
        key (str):
        body (CashflowPostV1CompaniesKeyAnalysisCashflowPostBody):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Any, Problem]]
     """


    kwargs = _get_kwargs(
        key=key,
body=body,

    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)

def sync(
    key: str,
    *,
    client: Union[AuthenticatedClient, Client],
    body: CashflowPostV1CompaniesKeyAnalysisCashflowPostBody,

) -> Optional[Union[Any, Problem]]:
    """ Cashflow Post

    Args:
        key (str):
        body (CashflowPostV1CompaniesKeyAnalysisCashflowPostBody):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Any, Problem]
     """


    return sync_detailed(
        key=key,
client=client,
body=body,

    ).parsed

async def asyncio_detailed(
    key: str,
    *,
    client: Union[AuthenticatedClient, Client],
    body: CashflowPostV1CompaniesKeyAnalysisCashflowPostBody,

) -> Response[Union[Any, Problem]]:
    """ Cashflow Post

    Args:
        key (str):
        body (CashflowPostV1CompaniesKeyAnalysisCashflowPostBody):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Any, Problem]]
     """


    kwargs = _get_kwargs(
        key=key,
body=body,

    )

    response = await client.get_async_httpx_client().request(
        **kwargs
    )

    return _build_response(client=client, response=response)

async def asyncio(
    key: str,
    *,
    client: Union[AuthenticatedClient, Client],
    body: CashflowPostV1CompaniesKeyAnalysisCashflowPostBody,

) -> Optional[Union[Any, Problem]]:
    """ Cashflow Post

    Args:
        key (str):
        body (CashflowPostV1CompaniesKeyAnalysisCashflowPostBody):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Any, Problem]
     """


    return (await asyncio_detailed(
        key=key,
client=client,
body=body,

    )).parsed
