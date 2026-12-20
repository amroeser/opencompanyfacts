from http import HTTPStatus
from typing import Any, Optional, Union, cast

import httpx

from ...client import AuthenticatedClient, Client
from ...types import Response, UNSET
from ... import errors

from ...models.problem import Problem
from ...models.screen_result import ScreenResult
from ...types import UNSET, Unset
from typing import cast
from typing import cast, Union
from typing import Union



def _get_kwargs(
    *,
    f: Union[None, Unset, list[str]] = UNSET,
    country: Union[None, Unset, list[str]] = UNSET,
    industry: Union[None, Unset, str] = UNSET,
    has_type: Union[None, Unset, list[str]] = UNSET,
    year: Union[None, Unset, int] = UNSET,
    index: Union[None, Unset, str] = UNSET,
    columns: Union[None, Unset, list[str]] = UNSET,
    sort: Union[Unset, str] = 'revenue',
    order: Union[Unset, str] = 'desc',
    limit: Union[Unset, int] = 50,
    offset: Union[Unset, int] = 0,

) -> dict[str, Any]:
    

    

    params: dict[str, Any] = {}

    json_f: Union[None, Unset, list[str]]
    if isinstance(f, Unset):
        json_f = UNSET
    elif isinstance(f, list):
        json_f = f


    else:
        json_f = f
    params["f"] = json_f

    json_country: Union[None, Unset, list[str]]
    if isinstance(country, Unset):
        json_country = UNSET
    elif isinstance(country, list):
        json_country = country


    else:
        json_country = country
    params["country"] = json_country

    json_industry: Union[None, Unset, str]
    if isinstance(industry, Unset):
        json_industry = UNSET
    else:
        json_industry = industry
    params["industry"] = json_industry

    json_has_type: Union[None, Unset, list[str]]
    if isinstance(has_type, Unset):
        json_has_type = UNSET
    elif isinstance(has_type, list):
        json_has_type = has_type


    else:
        json_has_type = has_type
    params["has_type"] = json_has_type

    json_year: Union[None, Unset, int]
    if isinstance(year, Unset):
        json_year = UNSET
    else:
        json_year = year
    params["year"] = json_year

    json_index: Union[None, Unset, str]
    if isinstance(index, Unset):
        json_index = UNSET
    else:
        json_index = index
    params["index"] = json_index

    json_columns: Union[None, Unset, list[str]]
    if isinstance(columns, Unset):
        json_columns = UNSET
    elif isinstance(columns, list):
        json_columns = columns


    else:
        json_columns = columns
    params["columns"] = json_columns

    params["sort"] = sort

    params["order"] = order

    params["limit"] = limit

    params["offset"] = offset


    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}


    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/v1/screener",
        "params": params,
    }


    return _kwargs


def _parse_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Optional[Union[Problem, ScreenResult]]:
    if response.status_code == 200:
        response_200 = ScreenResult.from_dict(response.json())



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


def _build_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Response[Union[Problem, ScreenResult]]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    *,
    client: Union[AuthenticatedClient, Client],
    f: Union[None, Unset, list[str]] = UNSET,
    country: Union[None, Unset, list[str]] = UNSET,
    industry: Union[None, Unset, str] = UNSET,
    has_type: Union[None, Unset, list[str]] = UNSET,
    year: Union[None, Unset, int] = UNSET,
    index: Union[None, Unset, str] = UNSET,
    columns: Union[None, Unset, list[str]] = UNSET,
    sort: Union[Unset, str] = 'revenue',
    order: Union[Unset, str] = 'desc',
    limit: Union[Unset, int] = 50,
    offset: Union[Unset, int] = 0,

) -> Response[Union[Problem, ScreenResult]]:
    """ Screener

     Filter companies on standardised line items, ratios and scores. Amounts are in each company's own
    reporting currency (no FX conversion), so absolute-amount filters compare across currencies only
    roughly;
    ratio and score filters are currency-neutral.

    Args:
        f (Union[None, Unset, list[str]]): filter code:op:value, op in gt|gte|lt|lte|eq|neq;
            repeatable, e.g. f=piotroski_f:gte:7&f=net_debt:lt:0
        country (Union[None, Unset, list[str]]):
        industry (Union[None, Unset, str]): substring of the industry label
        has_type (Union[None, Unset, list[str]]): company has at least one filing of these type
            codes
        year (Union[None, Unset, int]): fiscal year; default: latest year per company
        index (Union[None, Unset, str]): only members of this index (code from GET /v1/indices,
            e.g. DAX)
        columns (Union[None, Unset, list[str]]):
        sort (Union[Unset, str]):  Default: 'revenue'.
        order (Union[Unset, str]):  Default: 'desc'.
        limit (Union[Unset, int]):  Default: 50.
        offset (Union[Unset, int]):  Default: 0.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Problem, ScreenResult]]
     """


    kwargs = _get_kwargs(
        f=f,
country=country,
industry=industry,
has_type=has_type,
year=year,
index=index,
columns=columns,
sort=sort,
order=order,
limit=limit,
offset=offset,

    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)

def sync(
    *,
    client: Union[AuthenticatedClient, Client],
    f: Union[None, Unset, list[str]] = UNSET,
    country: Union[None, Unset, list[str]] = UNSET,
    industry: Union[None, Unset, str] = UNSET,
    has_type: Union[None, Unset, list[str]] = UNSET,
    year: Union[None, Unset, int] = UNSET,
    index: Union[None, Unset, str] = UNSET,
    columns: Union[None, Unset, list[str]] = UNSET,
    sort: Union[Unset, str] = 'revenue',
    order: Union[Unset, str] = 'desc',
    limit: Union[Unset, int] = 50,
    offset: Union[Unset, int] = 0,

) -> Optional[Union[Problem, ScreenResult]]:
    """ Screener

     Filter companies on standardised line items, ratios and scores. Amounts are in each company's own
    reporting currency (no FX conversion), so absolute-amount filters compare across currencies only
    roughly;
    ratio and score filters are currency-neutral.

    Args:
        f (Union[None, Unset, list[str]]): filter code:op:value, op in gt|gte|lt|lte|eq|neq;
            repeatable, e.g. f=piotroski_f:gte:7&f=net_debt:lt:0
        country (Union[None, Unset, list[str]]):
        industry (Union[None, Unset, str]): substring of the industry label
        has_type (Union[None, Unset, list[str]]): company has at least one filing of these type
            codes
        year (Union[None, Unset, int]): fiscal year; default: latest year per company
        index (Union[None, Unset, str]): only members of this index (code from GET /v1/indices,
            e.g. DAX)
        columns (Union[None, Unset, list[str]]):
        sort (Union[Unset, str]):  Default: 'revenue'.
        order (Union[Unset, str]):  Default: 'desc'.
        limit (Union[Unset, int]):  Default: 50.
        offset (Union[Unset, int]):  Default: 0.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Problem, ScreenResult]
     """


    return sync_detailed(
        client=client,
f=f,
country=country,
industry=industry,
has_type=has_type,
year=year,
index=index,
columns=columns,
sort=sort,
order=order,
limit=limit,
offset=offset,

    ).parsed

async def asyncio_detailed(
    *,
    client: Union[AuthenticatedClient, Client],
    f: Union[None, Unset, list[str]] = UNSET,
    country: Union[None, Unset, list[str]] = UNSET,
    industry: Union[None, Unset, str] = UNSET,
    has_type: Union[None, Unset, list[str]] = UNSET,
    year: Union[None, Unset, int] = UNSET,
    index: Union[None, Unset, str] = UNSET,
    columns: Union[None, Unset, list[str]] = UNSET,
    sort: Union[Unset, str] = 'revenue',
    order: Union[Unset, str] = 'desc',
    limit: Union[Unset, int] = 50,
    offset: Union[Unset, int] = 0,

) -> Response[Union[Problem, ScreenResult]]:
    """ Screener

     Filter companies on standardised line items, ratios and scores. Amounts are in each company's own
    reporting currency (no FX conversion), so absolute-amount filters compare across currencies only
    roughly;
    ratio and score filters are currency-neutral.

    Args:
        f (Union[None, Unset, list[str]]): filter code:op:value, op in gt|gte|lt|lte|eq|neq;
            repeatable, e.g. f=piotroski_f:gte:7&f=net_debt:lt:0
        country (Union[None, Unset, list[str]]):
        industry (Union[None, Unset, str]): substring of the industry label
        has_type (Union[None, Unset, list[str]]): company has at least one filing of these type
            codes
        year (Union[None, Unset, int]): fiscal year; default: latest year per company
        index (Union[None, Unset, str]): only members of this index (code from GET /v1/indices,
            e.g. DAX)
        columns (Union[None, Unset, list[str]]):
        sort (Union[Unset, str]):  Default: 'revenue'.
        order (Union[Unset, str]):  Default: 'desc'.
        limit (Union[Unset, int]):  Default: 50.
        offset (Union[Unset, int]):  Default: 0.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Problem, ScreenResult]]
     """


    kwargs = _get_kwargs(
        f=f,
country=country,
industry=industry,
has_type=has_type,
year=year,
index=index,
columns=columns,
sort=sort,
order=order,
limit=limit,
offset=offset,

    )

    response = await client.get_async_httpx_client().request(
        **kwargs
    )

    return _build_response(client=client, response=response)

async def asyncio(
    *,
    client: Union[AuthenticatedClient, Client],
    f: Union[None, Unset, list[str]] = UNSET,
    country: Union[None, Unset, list[str]] = UNSET,
    industry: Union[None, Unset, str] = UNSET,
    has_type: Union[None, Unset, list[str]] = UNSET,
    year: Union[None, Unset, int] = UNSET,
    index: Union[None, Unset, str] = UNSET,
    columns: Union[None, Unset, list[str]] = UNSET,
    sort: Union[Unset, str] = 'revenue',
    order: Union[Unset, str] = 'desc',
    limit: Union[Unset, int] = 50,
    offset: Union[Unset, int] = 0,

) -> Optional[Union[Problem, ScreenResult]]:
    """ Screener

     Filter companies on standardised line items, ratios and scores. Amounts are in each company's own
    reporting currency (no FX conversion), so absolute-amount filters compare across currencies only
    roughly;
    ratio and score filters are currency-neutral.

    Args:
        f (Union[None, Unset, list[str]]): filter code:op:value, op in gt|gte|lt|lte|eq|neq;
            repeatable, e.g. f=piotroski_f:gte:7&f=net_debt:lt:0
        country (Union[None, Unset, list[str]]):
        industry (Union[None, Unset, str]): substring of the industry label
        has_type (Union[None, Unset, list[str]]): company has at least one filing of these type
            codes
        year (Union[None, Unset, int]): fiscal year; default: latest year per company
        index (Union[None, Unset, str]): only members of this index (code from GET /v1/indices,
            e.g. DAX)
        columns (Union[None, Unset, list[str]]):
        sort (Union[Unset, str]):  Default: 'revenue'.
        order (Union[Unset, str]):  Default: 'desc'.
        limit (Union[Unset, int]):  Default: 50.
        offset (Union[Unset, int]):  Default: 0.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Problem, ScreenResult]
     """


    return (await asyncio_detailed(
        client=client,
f=f,
country=country,
industry=industry,
has_type=has_type,
year=year,
index=index,
columns=columns,
sort=sort,
order=order,
limit=limit,
offset=offset,

    )).parsed
