from http import HTTPStatus
from typing import Any, Optional, Union, cast

import httpx

from ...client import AuthenticatedClient, Client
from ...types import Response, UNSET
from ... import errors

from ...models.financials_v1_companies_key_financials_get_period import FinancialsV1CompaniesKeyFinancialsGetPeriod
from ...models.financials_v1_companies_key_financials_get_response_financials_v1_companies_key_financials_get import FinancialsV1CompaniesKeyFinancialsGetResponseFinancialsV1CompaniesKeyFinancialsGet
from ...models.financials_v1_companies_key_financials_get_statement import FinancialsV1CompaniesKeyFinancialsGetStatement
from ...models.financials_v1_companies_key_financials_get_view import FinancialsV1CompaniesKeyFinancialsGetView
from ...models.problem import Problem
from ...types import UNSET, Unset
from typing import cast
from typing import cast, Union
from typing import Union



def _get_kwargs(
    key: str,
    *,
    view: Union[Unset, FinancialsV1CompaniesKeyFinancialsGetView] = FinancialsV1CompaniesKeyFinancialsGetView.STANDARDIZED,
    statement: Union[Unset, FinancialsV1CompaniesKeyFinancialsGetStatement] = FinancialsV1CompaniesKeyFinancialsGetStatement.ALL,
    period: Union[Unset, FinancialsV1CompaniesKeyFinancialsGetPeriod] = FinancialsV1CompaniesKeyFinancialsGetPeriod.ANNUAL,
    from_year: Union[None, Unset, int] = UNSET,
    to_year: Union[None, Unset, int] = UNSET,
    include: Union[None, Unset, str] = UNSET,
    as_of: Union[None, Unset, str] = UNSET,
    filing: Union[None, Unset, str] = UNSET,

) -> dict[str, Any]:
    

    

    params: dict[str, Any] = {}

    json_view: Union[Unset, str] = UNSET
    if not isinstance(view, Unset):
        json_view = view.value

    params["view"] = json_view

    json_statement: Union[Unset, str] = UNSET
    if not isinstance(statement, Unset):
        json_statement = statement.value

    params["statement"] = json_statement

    json_period: Union[Unset, str] = UNSET
    if not isinstance(period, Unset):
        json_period = period.value

    params["period"] = json_period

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

    json_include: Union[None, Unset, str]
    if isinstance(include, Unset):
        json_include = UNSET
    else:
        json_include = include
    params["include"] = json_include

    json_as_of: Union[None, Unset, str]
    if isinstance(as_of, Unset):
        json_as_of = UNSET
    else:
        json_as_of = as_of
    params["as_of"] = json_as_of

    json_filing: Union[None, Unset, str]
    if isinstance(filing, Unset):
        json_filing = UNSET
    else:
        json_filing = filing
    params["filing"] = json_filing


    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}


    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/v1/companies/{key}/financials".format(key=key,),
        "params": params,
    }


    return _kwargs


def _parse_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Optional[Union[FinancialsV1CompaniesKeyFinancialsGetResponseFinancialsV1CompaniesKeyFinancialsGet, Problem]]:
    if response.status_code == 200:
        response_200 = FinancialsV1CompaniesKeyFinancialsGetResponseFinancialsV1CompaniesKeyFinancialsGet.from_dict(response.json())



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


def _build_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Response[Union[FinancialsV1CompaniesKeyFinancialsGetResponseFinancialsV1CompaniesKeyFinancialsGet, Problem]]:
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
    view: Union[Unset, FinancialsV1CompaniesKeyFinancialsGetView] = FinancialsV1CompaniesKeyFinancialsGetView.STANDARDIZED,
    statement: Union[Unset, FinancialsV1CompaniesKeyFinancialsGetStatement] = FinancialsV1CompaniesKeyFinancialsGetStatement.ALL,
    period: Union[Unset, FinancialsV1CompaniesKeyFinancialsGetPeriod] = FinancialsV1CompaniesKeyFinancialsGetPeriod.ANNUAL,
    from_year: Union[None, Unset, int] = UNSET,
    to_year: Union[None, Unset, int] = UNSET,
    include: Union[None, Unset, str] = UNSET,
    as_of: Union[None, Unset, str] = UNSET,
    filing: Union[None, Unset, str] = UNSET,

) -> Response[Union[FinancialsV1CompaniesKeyFinancialsGetResponseFinancialsV1CompaniesKeyFinancialsGet, Problem]]:
    """ Financials

     Standardised figures (every value names filing, concept and method) or the issuer's own statements.

    Args:
        key (str):
        view (Union[Unset, FinancialsV1CompaniesKeyFinancialsGetView]):  Default:
            FinancialsV1CompaniesKeyFinancialsGetView.STANDARDIZED.
        statement (Union[Unset, FinancialsV1CompaniesKeyFinancialsGetStatement]):  Default:
            FinancialsV1CompaniesKeyFinancialsGetStatement.ALL.
        period (Union[Unset, FinancialsV1CompaniesKeyFinancialsGetPeriod]):  Default:
            FinancialsV1CompaniesKeyFinancialsGetPeriod.ANNUAL.
        from_year (Union[None, Unset, int]):
        to_year (Union[None, Unset, int]):
        include (Union[None, Unset, str]): comma list: ratios, segments, revisions
        as_of (Union[None, Unset, str]): point in time (ISO date): values as known then
        filing (Union[None, Unset, str]): as_reported: filing id (default latest annual or interim
            filing)

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[FinancialsV1CompaniesKeyFinancialsGetResponseFinancialsV1CompaniesKeyFinancialsGet, Problem]]
     """


    kwargs = _get_kwargs(
        key=key,
view=view,
statement=statement,
period=period,
from_year=from_year,
to_year=to_year,
include=include,
as_of=as_of,
filing=filing,

    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)

def sync(
    key: str,
    *,
    client: Union[AuthenticatedClient, Client],
    view: Union[Unset, FinancialsV1CompaniesKeyFinancialsGetView] = FinancialsV1CompaniesKeyFinancialsGetView.STANDARDIZED,
    statement: Union[Unset, FinancialsV1CompaniesKeyFinancialsGetStatement] = FinancialsV1CompaniesKeyFinancialsGetStatement.ALL,
    period: Union[Unset, FinancialsV1CompaniesKeyFinancialsGetPeriod] = FinancialsV1CompaniesKeyFinancialsGetPeriod.ANNUAL,
    from_year: Union[None, Unset, int] = UNSET,
    to_year: Union[None, Unset, int] = UNSET,
    include: Union[None, Unset, str] = UNSET,
    as_of: Union[None, Unset, str] = UNSET,
    filing: Union[None, Unset, str] = UNSET,

) -> Optional[Union[FinancialsV1CompaniesKeyFinancialsGetResponseFinancialsV1CompaniesKeyFinancialsGet, Problem]]:
    """ Financials

     Standardised figures (every value names filing, concept and method) or the issuer's own statements.

    Args:
        key (str):
        view (Union[Unset, FinancialsV1CompaniesKeyFinancialsGetView]):  Default:
            FinancialsV1CompaniesKeyFinancialsGetView.STANDARDIZED.
        statement (Union[Unset, FinancialsV1CompaniesKeyFinancialsGetStatement]):  Default:
            FinancialsV1CompaniesKeyFinancialsGetStatement.ALL.
        period (Union[Unset, FinancialsV1CompaniesKeyFinancialsGetPeriod]):  Default:
            FinancialsV1CompaniesKeyFinancialsGetPeriod.ANNUAL.
        from_year (Union[None, Unset, int]):
        to_year (Union[None, Unset, int]):
        include (Union[None, Unset, str]): comma list: ratios, segments, revisions
        as_of (Union[None, Unset, str]): point in time (ISO date): values as known then
        filing (Union[None, Unset, str]): as_reported: filing id (default latest annual or interim
            filing)

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[FinancialsV1CompaniesKeyFinancialsGetResponseFinancialsV1CompaniesKeyFinancialsGet, Problem]
     """


    return sync_detailed(
        key=key,
client=client,
view=view,
statement=statement,
period=period,
from_year=from_year,
to_year=to_year,
include=include,
as_of=as_of,
filing=filing,

    ).parsed

async def asyncio_detailed(
    key: str,
    *,
    client: Union[AuthenticatedClient, Client],
    view: Union[Unset, FinancialsV1CompaniesKeyFinancialsGetView] = FinancialsV1CompaniesKeyFinancialsGetView.STANDARDIZED,
    statement: Union[Unset, FinancialsV1CompaniesKeyFinancialsGetStatement] = FinancialsV1CompaniesKeyFinancialsGetStatement.ALL,
    period: Union[Unset, FinancialsV1CompaniesKeyFinancialsGetPeriod] = FinancialsV1CompaniesKeyFinancialsGetPeriod.ANNUAL,
    from_year: Union[None, Unset, int] = UNSET,
    to_year: Union[None, Unset, int] = UNSET,
    include: Union[None, Unset, str] = UNSET,
    as_of: Union[None, Unset, str] = UNSET,
    filing: Union[None, Unset, str] = UNSET,

) -> Response[Union[FinancialsV1CompaniesKeyFinancialsGetResponseFinancialsV1CompaniesKeyFinancialsGet, Problem]]:
    """ Financials

     Standardised figures (every value names filing, concept and method) or the issuer's own statements.

    Args:
        key (str):
        view (Union[Unset, FinancialsV1CompaniesKeyFinancialsGetView]):  Default:
            FinancialsV1CompaniesKeyFinancialsGetView.STANDARDIZED.
        statement (Union[Unset, FinancialsV1CompaniesKeyFinancialsGetStatement]):  Default:
            FinancialsV1CompaniesKeyFinancialsGetStatement.ALL.
        period (Union[Unset, FinancialsV1CompaniesKeyFinancialsGetPeriod]):  Default:
            FinancialsV1CompaniesKeyFinancialsGetPeriod.ANNUAL.
        from_year (Union[None, Unset, int]):
        to_year (Union[None, Unset, int]):
        include (Union[None, Unset, str]): comma list: ratios, segments, revisions
        as_of (Union[None, Unset, str]): point in time (ISO date): values as known then
        filing (Union[None, Unset, str]): as_reported: filing id (default latest annual or interim
            filing)

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[FinancialsV1CompaniesKeyFinancialsGetResponseFinancialsV1CompaniesKeyFinancialsGet, Problem]]
     """


    kwargs = _get_kwargs(
        key=key,
view=view,
statement=statement,
period=period,
from_year=from_year,
to_year=to_year,
include=include,
as_of=as_of,
filing=filing,

    )

    response = await client.get_async_httpx_client().request(
        **kwargs
    )

    return _build_response(client=client, response=response)

async def asyncio(
    key: str,
    *,
    client: Union[AuthenticatedClient, Client],
    view: Union[Unset, FinancialsV1CompaniesKeyFinancialsGetView] = FinancialsV1CompaniesKeyFinancialsGetView.STANDARDIZED,
    statement: Union[Unset, FinancialsV1CompaniesKeyFinancialsGetStatement] = FinancialsV1CompaniesKeyFinancialsGetStatement.ALL,
    period: Union[Unset, FinancialsV1CompaniesKeyFinancialsGetPeriod] = FinancialsV1CompaniesKeyFinancialsGetPeriod.ANNUAL,
    from_year: Union[None, Unset, int] = UNSET,
    to_year: Union[None, Unset, int] = UNSET,
    include: Union[None, Unset, str] = UNSET,
    as_of: Union[None, Unset, str] = UNSET,
    filing: Union[None, Unset, str] = UNSET,

) -> Optional[Union[FinancialsV1CompaniesKeyFinancialsGetResponseFinancialsV1CompaniesKeyFinancialsGet, Problem]]:
    """ Financials

     Standardised figures (every value names filing, concept and method) or the issuer's own statements.

    Args:
        key (str):
        view (Union[Unset, FinancialsV1CompaniesKeyFinancialsGetView]):  Default:
            FinancialsV1CompaniesKeyFinancialsGetView.STANDARDIZED.
        statement (Union[Unset, FinancialsV1CompaniesKeyFinancialsGetStatement]):  Default:
            FinancialsV1CompaniesKeyFinancialsGetStatement.ALL.
        period (Union[Unset, FinancialsV1CompaniesKeyFinancialsGetPeriod]):  Default:
            FinancialsV1CompaniesKeyFinancialsGetPeriod.ANNUAL.
        from_year (Union[None, Unset, int]):
        to_year (Union[None, Unset, int]):
        include (Union[None, Unset, str]): comma list: ratios, segments, revisions
        as_of (Union[None, Unset, str]): point in time (ISO date): values as known then
        filing (Union[None, Unset, str]): as_reported: filing id (default latest annual or interim
            filing)

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[FinancialsV1CompaniesKeyFinancialsGetResponseFinancialsV1CompaniesKeyFinancialsGet, Problem]
     """


    return (await asyncio_detailed(
        key=key,
client=client,
view=view,
statement=statement,
period=period,
from_year=from_year,
to_year=to_year,
include=include,
as_of=as_of,
filing=filing,

    )).parsed
