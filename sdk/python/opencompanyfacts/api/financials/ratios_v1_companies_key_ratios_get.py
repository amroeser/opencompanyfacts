from http import HTTPStatus
from typing import Any, Optional, Union, cast

import httpx

from ...client import AuthenticatedClient, Client
from ...types import Response, UNSET
from ... import errors

from ...models.problem import Problem
from ...models.ratios_v1_companies_key_ratios_get_response_ratios_v1_companies_key_ratios_get import RatiosV1CompaniesKeyRatiosGetResponseRatiosV1CompaniesKeyRatiosGet
from ...types import UNSET, Unset
from typing import cast
from typing import cast, Union
from typing import Union



def _get_kwargs(
    key: str,
    *,
    from_year: Union[None, Unset, int] = UNSET,
    to_year: Union[None, Unset, int] = UNSET,
    as_of: Union[None, Unset, str] = UNSET,

) -> dict[str, Any]:
    

    

    params: dict[str, Any] = {}

    json_from_year: Union[None, Unset, int]
    if isinstance(from_year, Unset):
        json_from_year = UNSET
    else:
        json_from_year = from_year
    params["from_year"] = json_from_year

    json_to_year: Union[None, Unset, int]
    if isinstance(to_year, Unset):
        json_to_year = UNSET
    else:
        json_to_year = to_year
    params["to_year"] = json_to_year

    json_as_of: Union[None, Unset, str]
    if isinstance(as_of, Unset):
        json_as_of = UNSET
    else:
        json_as_of = as_of
    params["as_of"] = json_as_of


    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}


    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/v1/companies/{key}/ratios".format(key=key,),
        "params": params,
    }


    return _kwargs


def _parse_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Optional[Union[Problem, RatiosV1CompaniesKeyRatiosGetResponseRatiosV1CompaniesKeyRatiosGet]]:
    if response.status_code == 200:
        response_200 = RatiosV1CompaniesKeyRatiosGetResponseRatiosV1CompaniesKeyRatiosGet.from_dict(response.json())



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


def _build_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Response[Union[Problem, RatiosV1CompaniesKeyRatiosGetResponseRatiosV1CompaniesKeyRatiosGet]]:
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
    from_year: Union[None, Unset, int] = UNSET,
    to_year: Union[None, Unset, int] = UNSET,
    as_of: Union[None, Unset, str] = UNSET,

) -> Response[Union[Problem, RatiosV1CompaniesKeyRatiosGetResponseRatiosV1CompaniesKeyRatiosGet]]:
    """ Ratios

     Ratios with formula, inputs and null reasons, from standardised annual values.

    Args:
        key (str):
        from_year (Union[None, Unset, int]):
        to_year (Union[None, Unset, int]):
        as_of (Union[None, Unset, str]):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Problem, RatiosV1CompaniesKeyRatiosGetResponseRatiosV1CompaniesKeyRatiosGet]]
     """


    kwargs = _get_kwargs(
        key=key,
from_year=from_year,
to_year=to_year,
as_of=as_of,

    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)

def sync(
    key: str,
    *,
    client: Union[AuthenticatedClient, Client],
    from_year: Union[None, Unset, int] = UNSET,
    to_year: Union[None, Unset, int] = UNSET,
    as_of: Union[None, Unset, str] = UNSET,

) -> Optional[Union[Problem, RatiosV1CompaniesKeyRatiosGetResponseRatiosV1CompaniesKeyRatiosGet]]:
    """ Ratios

     Ratios with formula, inputs and null reasons, from standardised annual values.

    Args:
        key (str):
        from_year (Union[None, Unset, int]):
        to_year (Union[None, Unset, int]):
        as_of (Union[None, Unset, str]):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Problem, RatiosV1CompaniesKeyRatiosGetResponseRatiosV1CompaniesKeyRatiosGet]
     """


    return sync_detailed(
        key=key,
client=client,
from_year=from_year,
to_year=to_year,
as_of=as_of,

    ).parsed

async def asyncio_detailed(
    key: str,
    *,
    client: Union[AuthenticatedClient, Client],
    from_year: Union[None, Unset, int] = UNSET,
    to_year: Union[None, Unset, int] = UNSET,
    as_of: Union[None, Unset, str] = UNSET,

) -> Response[Union[Problem, RatiosV1CompaniesKeyRatiosGetResponseRatiosV1CompaniesKeyRatiosGet]]:
    """ Ratios

     Ratios with formula, inputs and null reasons, from standardised annual values.

    Args:
        key (str):
        from_year (Union[None, Unset, int]):
        to_year (Union[None, Unset, int]):
        as_of (Union[None, Unset, str]):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Problem, RatiosV1CompaniesKeyRatiosGetResponseRatiosV1CompaniesKeyRatiosGet]]
     """


    kwargs = _get_kwargs(
        key=key,
from_year=from_year,
to_year=to_year,
as_of=as_of,

    )

    response = await client.get_async_httpx_client().request(
        **kwargs
    )

    return _build_response(client=client, response=response)

async def asyncio(
    key: str,
    *,
    client: Union[AuthenticatedClient, Client],
    from_year: Union[None, Unset, int] = UNSET,
    to_year: Union[None, Unset, int] = UNSET,
    as_of: Union[None, Unset, str] = UNSET,

) -> Optional[Union[Problem, RatiosV1CompaniesKeyRatiosGetResponseRatiosV1CompaniesKeyRatiosGet]]:
    """ Ratios

     Ratios with formula, inputs and null reasons, from standardised annual values.

    Args:
        key (str):
        from_year (Union[None, Unset, int]):
        to_year (Union[None, Unset, int]):
        as_of (Union[None, Unset, str]):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Problem, RatiosV1CompaniesKeyRatiosGetResponseRatiosV1CompaniesKeyRatiosGet]
     """


    return (await asyncio_detailed(
        key=key,
client=client,
from_year=from_year,
to_year=to_year,
as_of=as_of,

    )).parsed
