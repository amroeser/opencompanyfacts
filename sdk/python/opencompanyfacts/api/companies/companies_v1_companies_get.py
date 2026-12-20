from http import HTTPStatus
from typing import Any, Optional, Union, cast

import httpx

from ...client import AuthenticatedClient, Client
from ...types import Response, UNSET
from ... import errors

from ...models.company_page import CompanyPage
from ...models.problem import Problem
from ...types import UNSET, Unset
from typing import cast
from typing import cast, Union
from typing import Union



def _get_kwargs(
    *,
    q: Union[None, Unset, str] = UNSET,
    country: Union[None, Unset, list[str]] = UNSET,
    industry: Union[None, Unset, list[str]] = UNSET,
    oics: Union[None, Unset, str] = UNSET,
    has_financials: Union[None, Unset, bool] = UNSET,
    has_text: Union[None, Unset, bool] = UNSET,
    index: Union[None, Unset, str] = UNSET,
    sort: Union[Unset, str] = 'filings',
    limit: Union[Unset, int] = 50,
    offset: Union[Unset, int] = 0,

) -> dict[str, Any]:
    

    

    params: dict[str, Any] = {}

    json_q: Union[None, Unset, str]
    if isinstance(q, Unset):
        json_q = UNSET
    else:
        json_q = q
    params["q"] = json_q

    json_country: Union[None, Unset, list[str]]
    if isinstance(country, Unset):
        json_country = UNSET
    elif isinstance(country, list):
        json_country = country


    else:
        json_country = country
    params["country"] = json_country

    json_industry: Union[None, Unset, list[str]]
    if isinstance(industry, Unset):
        json_industry = UNSET
    elif isinstance(industry, list):
        json_industry = industry


    else:
        json_industry = industry
    params["industry"] = json_industry

    json_oics: Union[None, Unset, str]
    if isinstance(oics, Unset):
        json_oics = UNSET
    else:
        json_oics = oics
    params["oics"] = json_oics

    json_has_financials: Union[None, Unset, bool]
    if isinstance(has_financials, Unset):
        json_has_financials = UNSET
    else:
        json_has_financials = has_financials
    params["has_financials"] = json_has_financials

    json_has_text: Union[None, Unset, bool]
    if isinstance(has_text, Unset):
        json_has_text = UNSET
    else:
        json_has_text = has_text
    params["has_text"] = json_has_text

    json_index: Union[None, Unset, str]
    if isinstance(index, Unset):
        json_index = UNSET
    else:
        json_index = index
    params["index"] = json_index

    params["sort"] = sort

    params["limit"] = limit

    params["offset"] = offset


    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}


    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/v1/companies",
        "params": params,
    }


    return _kwargs


def _parse_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Optional[Union[CompanyPage, Problem]]:
    if response.status_code == 200:
        response_200 = CompanyPage.from_dict(response.json())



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


def _build_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Response[Union[CompanyPage, Problem]]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    *,
    client: Union[AuthenticatedClient, Client],
    q: Union[None, Unset, str] = UNSET,
    country: Union[None, Unset, list[str]] = UNSET,
    industry: Union[None, Unset, list[str]] = UNSET,
    oics: Union[None, Unset, str] = UNSET,
    has_financials: Union[None, Unset, bool] = UNSET,
    has_text: Union[None, Unset, bool] = UNSET,
    index: Union[None, Unset, str] = UNSET,
    sort: Union[Unset, str] = 'filings',
    limit: Union[Unset, int] = 50,
    offset: Union[Unset, int] = 0,

) -> Response[Union[CompanyPage, Problem]]:
    """ Companies

     Company directory with filters. Merged duplicates are hidden. `country`/`industry` may repeat or be
    comma lists.

    Args:
        q (Union[None, Unset, str]):
        country (Union[None, Unset, list[str]]):
        industry (Union[None, Unset, list[str]]):
        oics (Union[None, Unset, str]):
        has_financials (Union[None, Unset, bool]):
        has_text (Union[None, Unset, bool]):
        index (Union[None, Unset, str]): Index code, e.g. DAX, SDAX, SPX
        sort (Union[Unset, str]):  Default: 'filings'.
        limit (Union[Unset, int]):  Default: 50.
        offset (Union[Unset, int]):  Default: 0.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[CompanyPage, Problem]]
     """


    kwargs = _get_kwargs(
        q=q,
country=country,
industry=industry,
oics=oics,
has_financials=has_financials,
has_text=has_text,
index=index,
sort=sort,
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
    q: Union[None, Unset, str] = UNSET,
    country: Union[None, Unset, list[str]] = UNSET,
    industry: Union[None, Unset, list[str]] = UNSET,
    oics: Union[None, Unset, str] = UNSET,
    has_financials: Union[None, Unset, bool] = UNSET,
    has_text: Union[None, Unset, bool] = UNSET,
    index: Union[None, Unset, str] = UNSET,
    sort: Union[Unset, str] = 'filings',
    limit: Union[Unset, int] = 50,
    offset: Union[Unset, int] = 0,

) -> Optional[Union[CompanyPage, Problem]]:
    """ Companies

     Company directory with filters. Merged duplicates are hidden. `country`/`industry` may repeat or be
    comma lists.

    Args:
        q (Union[None, Unset, str]):
        country (Union[None, Unset, list[str]]):
        industry (Union[None, Unset, list[str]]):
        oics (Union[None, Unset, str]):
        has_financials (Union[None, Unset, bool]):
        has_text (Union[None, Unset, bool]):
        index (Union[None, Unset, str]): Index code, e.g. DAX, SDAX, SPX
        sort (Union[Unset, str]):  Default: 'filings'.
        limit (Union[Unset, int]):  Default: 50.
        offset (Union[Unset, int]):  Default: 0.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[CompanyPage, Problem]
     """


    return sync_detailed(
        client=client,
q=q,
country=country,
industry=industry,
oics=oics,
has_financials=has_financials,
has_text=has_text,
index=index,
sort=sort,
limit=limit,
offset=offset,

    ).parsed

async def asyncio_detailed(
    *,
    client: Union[AuthenticatedClient, Client],
    q: Union[None, Unset, str] = UNSET,
    country: Union[None, Unset, list[str]] = UNSET,
    industry: Union[None, Unset, list[str]] = UNSET,
    oics: Union[None, Unset, str] = UNSET,
    has_financials: Union[None, Unset, bool] = UNSET,
    has_text: Union[None, Unset, bool] = UNSET,
    index: Union[None, Unset, str] = UNSET,
    sort: Union[Unset, str] = 'filings',
    limit: Union[Unset, int] = 50,
    offset: Union[Unset, int] = 0,

) -> Response[Union[CompanyPage, Problem]]:
    """ Companies

     Company directory with filters. Merged duplicates are hidden. `country`/`industry` may repeat or be
    comma lists.

    Args:
        q (Union[None, Unset, str]):
        country (Union[None, Unset, list[str]]):
        industry (Union[None, Unset, list[str]]):
        oics (Union[None, Unset, str]):
        has_financials (Union[None, Unset, bool]):
        has_text (Union[None, Unset, bool]):
        index (Union[None, Unset, str]): Index code, e.g. DAX, SDAX, SPX
        sort (Union[Unset, str]):  Default: 'filings'.
        limit (Union[Unset, int]):  Default: 50.
        offset (Union[Unset, int]):  Default: 0.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[CompanyPage, Problem]]
     """


    kwargs = _get_kwargs(
        q=q,
country=country,
industry=industry,
oics=oics,
has_financials=has_financials,
has_text=has_text,
index=index,
sort=sort,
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
    q: Union[None, Unset, str] = UNSET,
    country: Union[None, Unset, list[str]] = UNSET,
    industry: Union[None, Unset, list[str]] = UNSET,
    oics: Union[None, Unset, str] = UNSET,
    has_financials: Union[None, Unset, bool] = UNSET,
    has_text: Union[None, Unset, bool] = UNSET,
    index: Union[None, Unset, str] = UNSET,
    sort: Union[Unset, str] = 'filings',
    limit: Union[Unset, int] = 50,
    offset: Union[Unset, int] = 0,

) -> Optional[Union[CompanyPage, Problem]]:
    """ Companies

     Company directory with filters. Merged duplicates are hidden. `country`/`industry` may repeat or be
    comma lists.

    Args:
        q (Union[None, Unset, str]):
        country (Union[None, Unset, list[str]]):
        industry (Union[None, Unset, list[str]]):
        oics (Union[None, Unset, str]):
        has_financials (Union[None, Unset, bool]):
        has_text (Union[None, Unset, bool]):
        index (Union[None, Unset, str]): Index code, e.g. DAX, SDAX, SPX
        sort (Union[Unset, str]):  Default: 'filings'.
        limit (Union[Unset, int]):  Default: 50.
        offset (Union[Unset, int]):  Default: 0.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[CompanyPage, Problem]
     """


    return (await asyncio_detailed(
        client=client,
q=q,
country=country,
industry=industry,
oics=oics,
has_financials=has_financials,
has_text=has_text,
index=index,
sort=sort,
limit=limit,
offset=offset,

    )).parsed
