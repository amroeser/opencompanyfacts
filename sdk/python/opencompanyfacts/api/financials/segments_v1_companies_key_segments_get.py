from http import HTTPStatus
from typing import Any, Optional, Union, cast

import httpx

from ...client import AuthenticatedClient, Client
from ...types import Response, UNSET
from ... import errors

from ...models.problem import Problem
from ...models.segments_v1_companies_key_segments_get_response_segments_v1_companies_key_segments_get import SegmentsV1CompaniesKeySegmentsGetResponseSegmentsV1CompaniesKeySegmentsGet
from ...types import UNSET, Unset
from typing import cast
from typing import cast, Union
from typing import Union



def _get_kwargs(
    key: str,
    *,
    year: Union[None, Unset, int] = UNSET,
    axis: Union[None, Unset, str] = UNSET,

) -> dict[str, Any]:
    

    

    params: dict[str, Any] = {}

    json_year: Union[None, Unset, int]
    if isinstance(year, Unset):
        json_year = UNSET
    else:
        json_year = year
    params["year"] = json_year

    json_axis: Union[None, Unset, str]
    if isinstance(axis, Unset):
        json_axis = UNSET
    else:
        json_axis = axis
    params["axis"] = json_axis


    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}


    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/v1/companies/{key}/segments".format(key=key,),
        "params": params,
    }


    return _kwargs


def _parse_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Optional[Union[Problem, SegmentsV1CompaniesKeySegmentsGetResponseSegmentsV1CompaniesKeySegmentsGet]]:
    if response.status_code == 200:
        response_200 = SegmentsV1CompaniesKeySegmentsGetResponseSegmentsV1CompaniesKeySegmentsGet.from_dict(response.json())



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


def _build_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Response[Union[Problem, SegmentsV1CompaniesKeySegmentsGetResponseSegmentsV1CompaniesKeySegmentsGet]]:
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
    year: Union[None, Unset, int] = UNSET,
    axis: Union[None, Unset, str] = UNSET,

) -> Response[Union[Problem, SegmentsV1CompaniesKeySegmentsGetResponseSegmentsV1CompaniesKeySegmentsGet]]:
    """ Segments

     Business, geographic and product breakdowns from dimensional XBRL facts (annual reports).

    Args:
        key (str):
        year (Union[None, Unset, int]):
        axis (Union[None, Unset, str]):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Problem, SegmentsV1CompaniesKeySegmentsGetResponseSegmentsV1CompaniesKeySegmentsGet]]
     """


    kwargs = _get_kwargs(
        key=key,
year=year,
axis=axis,

    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)

def sync(
    key: str,
    *,
    client: Union[AuthenticatedClient, Client],
    year: Union[None, Unset, int] = UNSET,
    axis: Union[None, Unset, str] = UNSET,

) -> Optional[Union[Problem, SegmentsV1CompaniesKeySegmentsGetResponseSegmentsV1CompaniesKeySegmentsGet]]:
    """ Segments

     Business, geographic and product breakdowns from dimensional XBRL facts (annual reports).

    Args:
        key (str):
        year (Union[None, Unset, int]):
        axis (Union[None, Unset, str]):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Problem, SegmentsV1CompaniesKeySegmentsGetResponseSegmentsV1CompaniesKeySegmentsGet]
     """


    return sync_detailed(
        key=key,
client=client,
year=year,
axis=axis,

    ).parsed

async def asyncio_detailed(
    key: str,
    *,
    client: Union[AuthenticatedClient, Client],
    year: Union[None, Unset, int] = UNSET,
    axis: Union[None, Unset, str] = UNSET,

) -> Response[Union[Problem, SegmentsV1CompaniesKeySegmentsGetResponseSegmentsV1CompaniesKeySegmentsGet]]:
    """ Segments

     Business, geographic and product breakdowns from dimensional XBRL facts (annual reports).

    Args:
        key (str):
        year (Union[None, Unset, int]):
        axis (Union[None, Unset, str]):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Problem, SegmentsV1CompaniesKeySegmentsGetResponseSegmentsV1CompaniesKeySegmentsGet]]
     """


    kwargs = _get_kwargs(
        key=key,
year=year,
axis=axis,

    )

    response = await client.get_async_httpx_client().request(
        **kwargs
    )

    return _build_response(client=client, response=response)

async def asyncio(
    key: str,
    *,
    client: Union[AuthenticatedClient, Client],
    year: Union[None, Unset, int] = UNSET,
    axis: Union[None, Unset, str] = UNSET,

) -> Optional[Union[Problem, SegmentsV1CompaniesKeySegmentsGetResponseSegmentsV1CompaniesKeySegmentsGet]]:
    """ Segments

     Business, geographic and product breakdowns from dimensional XBRL facts (annual reports).

    Args:
        key (str):
        year (Union[None, Unset, int]):
        axis (Union[None, Unset, str]):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Problem, SegmentsV1CompaniesKeySegmentsGetResponseSegmentsV1CompaniesKeySegmentsGet]
     """


    return (await asyncio_detailed(
        key=key,
client=client,
year=year,
axis=axis,

    )).parsed
