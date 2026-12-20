from http import HTTPStatus
from typing import Any, Optional, Union, cast

import httpx

from ...client import AuthenticatedClient, Client
from ...types import Response, UNSET
from ... import errors

from ...models.filing import Filing
from ...models.problem import Problem
from ...types import UNSET, Unset
from typing import cast
from typing import cast, Union
from typing import Union



def _get_kwargs(
    company_id: str,
    *,
    category: Union[None, Unset, str] = UNSET,
    type_: Union[None, Unset, list[str]] = UNSET,
    format_: Union[None, Unset, list[str]] = UNSET,
    from_: Union[None, Unset, str] = UNSET,
    to: Union[None, Unset, str] = UNSET,
    year: Union[None, Unset, int] = UNSET,
    limit: Union[Unset, int] = 50,

) -> dict[str, Any]:
    

    

    params: dict[str, Any] = {}

    json_category: Union[None, Unset, str]
    if isinstance(category, Unset):
        json_category = UNSET
    else:
        json_category = category
    params["category"] = json_category

    json_type_: Union[None, Unset, list[str]]
    if isinstance(type_, Unset):
        json_type_ = UNSET
    elif isinstance(type_, list):
        json_type_ = type_


    else:
        json_type_ = type_
    params["type"] = json_type_

    json_format_: Union[None, Unset, list[str]]
    if isinstance(format_, Unset):
        json_format_ = UNSET
    elif isinstance(format_, list):
        json_format_ = format_


    else:
        json_format_ = format_
    params["format"] = json_format_

    json_from_: Union[None, Unset, str]
    if isinstance(from_, Unset):
        json_from_ = UNSET
    else:
        json_from_ = from_
    params["from"] = json_from_

    json_to: Union[None, Unset, str]
    if isinstance(to, Unset):
        json_to = UNSET
    else:
        json_to = to
    params["to"] = json_to

    json_year: Union[None, Unset, int]
    if isinstance(year, Unset):
        json_year = UNSET
    else:
        json_year = year
    params["year"] = json_year

    params["limit"] = limit


    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}


    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/v1/companies/{company_id}/filings".format(company_id=company_id,),
        "params": params,
    }


    return _kwargs


def _parse_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Optional[Union[Problem, list['Filing']]]:
    if response.status_code == 200:
        response_200 = []
        _response_200 = response.json()
        for response_200_item_data in (_response_200):
            response_200_item = Filing.from_dict(response_200_item_data)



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


def _build_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Response[Union[Problem, list['Filing']]]:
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
    category: Union[None, Unset, str] = UNSET,
    type_: Union[None, Unset, list[str]] = UNSET,
    format_: Union[None, Unset, list[str]] = UNSET,
    from_: Union[None, Unset, str] = UNSET,
    to: Union[None, Unset, str] = UNSET,
    year: Union[None, Unset, int] = UNSET,
    limit: Union[Unset, int] = 50,

) -> Response[Union[Problem, list['Filing']]]:
    """ Company Filings V2

     A company's filings, newest first, filterable by category key, type code, date range and fiscal
    year.

    Args:
        company_id (str):
        category (Union[None, Unset, str]):
        type_ (Union[None, Unset, list[str]]):
        format_ (Union[None, Unset, list[str]]):
        from_ (Union[None, Unset, str]):
        to (Union[None, Unset, str]):
        year (Union[None, Unset, int]):
        limit (Union[Unset, int]):  Default: 50.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Problem, list['Filing']]]
     """


    kwargs = _get_kwargs(
        company_id=company_id,
category=category,
type_=type_,
format_=format_,
from_=from_,
to=to,
year=year,
limit=limit,

    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)

def sync(
    company_id: str,
    *,
    client: Union[AuthenticatedClient, Client],
    category: Union[None, Unset, str] = UNSET,
    type_: Union[None, Unset, list[str]] = UNSET,
    format_: Union[None, Unset, list[str]] = UNSET,
    from_: Union[None, Unset, str] = UNSET,
    to: Union[None, Unset, str] = UNSET,
    year: Union[None, Unset, int] = UNSET,
    limit: Union[Unset, int] = 50,

) -> Optional[Union[Problem, list['Filing']]]:
    """ Company Filings V2

     A company's filings, newest first, filterable by category key, type code, date range and fiscal
    year.

    Args:
        company_id (str):
        category (Union[None, Unset, str]):
        type_ (Union[None, Unset, list[str]]):
        format_ (Union[None, Unset, list[str]]):
        from_ (Union[None, Unset, str]):
        to (Union[None, Unset, str]):
        year (Union[None, Unset, int]):
        limit (Union[Unset, int]):  Default: 50.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Problem, list['Filing']]
     """


    return sync_detailed(
        company_id=company_id,
client=client,
category=category,
type_=type_,
format_=format_,
from_=from_,
to=to,
year=year,
limit=limit,

    ).parsed

async def asyncio_detailed(
    company_id: str,
    *,
    client: Union[AuthenticatedClient, Client],
    category: Union[None, Unset, str] = UNSET,
    type_: Union[None, Unset, list[str]] = UNSET,
    format_: Union[None, Unset, list[str]] = UNSET,
    from_: Union[None, Unset, str] = UNSET,
    to: Union[None, Unset, str] = UNSET,
    year: Union[None, Unset, int] = UNSET,
    limit: Union[Unset, int] = 50,

) -> Response[Union[Problem, list['Filing']]]:
    """ Company Filings V2

     A company's filings, newest first, filterable by category key, type code, date range and fiscal
    year.

    Args:
        company_id (str):
        category (Union[None, Unset, str]):
        type_ (Union[None, Unset, list[str]]):
        format_ (Union[None, Unset, list[str]]):
        from_ (Union[None, Unset, str]):
        to (Union[None, Unset, str]):
        year (Union[None, Unset, int]):
        limit (Union[Unset, int]):  Default: 50.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Problem, list['Filing']]]
     """


    kwargs = _get_kwargs(
        company_id=company_id,
category=category,
type_=type_,
format_=format_,
from_=from_,
to=to,
year=year,
limit=limit,

    )

    response = await client.get_async_httpx_client().request(
        **kwargs
    )

    return _build_response(client=client, response=response)

async def asyncio(
    company_id: str,
    *,
    client: Union[AuthenticatedClient, Client],
    category: Union[None, Unset, str] = UNSET,
    type_: Union[None, Unset, list[str]] = UNSET,
    format_: Union[None, Unset, list[str]] = UNSET,
    from_: Union[None, Unset, str] = UNSET,
    to: Union[None, Unset, str] = UNSET,
    year: Union[None, Unset, int] = UNSET,
    limit: Union[Unset, int] = 50,

) -> Optional[Union[Problem, list['Filing']]]:
    """ Company Filings V2

     A company's filings, newest first, filterable by category key, type code, date range and fiscal
    year.

    Args:
        company_id (str):
        category (Union[None, Unset, str]):
        type_ (Union[None, Unset, list[str]]):
        format_ (Union[None, Unset, list[str]]):
        from_ (Union[None, Unset, str]):
        to (Union[None, Unset, str]):
        year (Union[None, Unset, int]):
        limit (Union[Unset, int]):  Default: 50.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Problem, list['Filing']]
     """


    return (await asyncio_detailed(
        company_id=company_id,
client=client,
category=category,
type_=type_,
format_=format_,
from_=from_,
to=to,
year=year,
limit=limit,

    )).parsed
