from http import HTTPStatus
from typing import Any, Optional, Union, cast

import httpx

from ...client import AuthenticatedClient, Client
from ...types import Response, UNSET
from ... import errors

from ...models.company_indices_v1_companies_key_indices_get_response_200_item import CompanyIndicesV1CompaniesKeyIndicesGetResponse200Item
from ...models.problem import Problem
from typing import cast



def _get_kwargs(
    key: str,

) -> dict[str, Any]:
    

    

    

    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/v1/companies/{key}/indices".format(key=key,),
    }


    return _kwargs


def _parse_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Optional[Union[Problem, list['CompanyIndicesV1CompaniesKeyIndicesGetResponse200Item']]]:
    if response.status_code == 200:
        response_200 = []
        _response_200 = response.json()
        for response_200_item_data in (_response_200):
            response_200_item = CompanyIndicesV1CompaniesKeyIndicesGetResponse200Item.from_dict(response_200_item_data)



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


def _build_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Response[Union[Problem, list['CompanyIndicesV1CompaniesKeyIndicesGetResponse200Item']]]:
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

) -> Response[Union[Problem, list['CompanyIndicesV1CompaniesKeyIndicesGetResponse200Item']]]:
    """ Company Indices

     Indices a company belongs to (code, name, as-of date).

    Args:
        key (str):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Problem, list['CompanyIndicesV1CompaniesKeyIndicesGetResponse200Item']]]
     """


    kwargs = _get_kwargs(
        key=key,

    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)

def sync(
    key: str,
    *,
    client: Union[AuthenticatedClient, Client],

) -> Optional[Union[Problem, list['CompanyIndicesV1CompaniesKeyIndicesGetResponse200Item']]]:
    """ Company Indices

     Indices a company belongs to (code, name, as-of date).

    Args:
        key (str):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Problem, list['CompanyIndicesV1CompaniesKeyIndicesGetResponse200Item']]
     """


    return sync_detailed(
        key=key,
client=client,

    ).parsed

async def asyncio_detailed(
    key: str,
    *,
    client: Union[AuthenticatedClient, Client],

) -> Response[Union[Problem, list['CompanyIndicesV1CompaniesKeyIndicesGetResponse200Item']]]:
    """ Company Indices

     Indices a company belongs to (code, name, as-of date).

    Args:
        key (str):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Problem, list['CompanyIndicesV1CompaniesKeyIndicesGetResponse200Item']]]
     """


    kwargs = _get_kwargs(
        key=key,

    )

    response = await client.get_async_httpx_client().request(
        **kwargs
    )

    return _build_response(client=client, response=response)

async def asyncio(
    key: str,
    *,
    client: Union[AuthenticatedClient, Client],

) -> Optional[Union[Problem, list['CompanyIndicesV1CompaniesKeyIndicesGetResponse200Item']]]:
    """ Company Indices

     Indices a company belongs to (code, name, as-of date).

    Args:
        key (str):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Problem, list['CompanyIndicesV1CompaniesKeyIndicesGetResponse200Item']]
     """


    return (await asyncio_detailed(
        key=key,
client=client,

    )).parsed
