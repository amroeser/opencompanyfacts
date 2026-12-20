from http import HTTPStatus
from typing import Any, Optional, Union, cast

import httpx

from ...client import AuthenticatedClient, Client
from ...types import Response, UNSET
from ... import errors

from ...models.problem import Problem
from ...models.valuation_workbench_v1_companies_key_valuation_workbench_get_beta_source_type_0 import ValuationWorkbenchV1CompaniesKeyValuationWorkbenchGetBetaSourceType0
from ...models.valuation_workbench_v1_companies_key_valuation_workbench_get_multiple_method import ValuationWorkbenchV1CompaniesKeyValuationWorkbenchGetMultipleMethod
from ...types import UNSET, Unset
from dateutil.parser import isoparse
from typing import cast
from typing import cast, Union
from typing import Union
import datetime



def _get_kwargs(
    key: str,
    *,
    valuation_date: Union[None, Unset, datetime.date] = UNSET,
    multiple_method: Union[Unset, ValuationWorkbenchV1CompaniesKeyValuationWorkbenchGetMultipleMethod] = ValuationWorkbenchV1CompaniesKeyValuationWorkbenchGetMultipleMethod.MEDIAN,
    beta_source: Union[None, Unset, ValuationWorkbenchV1CompaniesKeyValuationWorkbenchGetBetaSourceType0] = UNSET,
    terminal_growth: Union[None, Unset, float] = UNSET,

) -> dict[str, Any]:
    

    

    params: dict[str, Any] = {}

    json_valuation_date: Union[None, Unset, str]
    if isinstance(valuation_date, Unset):
        json_valuation_date = UNSET
    elif isinstance(valuation_date, datetime.date):
        json_valuation_date = valuation_date.isoformat()
    else:
        json_valuation_date = valuation_date
    params["valuation_date"] = json_valuation_date

    json_multiple_method: Union[Unset, str] = UNSET
    if not isinstance(multiple_method, Unset):
        json_multiple_method = multiple_method.value

    params["multiple_method"] = json_multiple_method

    json_beta_source: Union[None, Unset, str]
    if isinstance(beta_source, Unset):
        json_beta_source = UNSET
    elif isinstance(beta_source, ValuationWorkbenchV1CompaniesKeyValuationWorkbenchGetBetaSourceType0):
        json_beta_source = beta_source.value
    else:
        json_beta_source = beta_source
    params["beta_source"] = json_beta_source

    json_terminal_growth: Union[None, Unset, float]
    if isinstance(terminal_growth, Unset):
        json_terminal_growth = UNSET
    else:
        json_terminal_growth = terminal_growth
    params["terminal_growth"] = json_terminal_growth


    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}


    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/v1/companies/{key}/valuation/workbench".format(key=key,),
        "params": params,
    }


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
    valuation_date: Union[None, Unset, datetime.date] = UNSET,
    multiple_method: Union[Unset, ValuationWorkbenchV1CompaniesKeyValuationWorkbenchGetMultipleMethod] = ValuationWorkbenchV1CompaniesKeyValuationWorkbenchGetMultipleMethod.MEDIAN,
    beta_source: Union[None, Unset, ValuationWorkbenchV1CompaniesKeyValuationWorkbenchGetBetaSourceType0] = UNSET,
    terminal_growth: Union[None, Unset, float] = UNSET,

) -> Response[Union[Any, Problem]]:
    """ Valuation Workbench

     Standards-transparent valuation with default inputs: three-statement model, entity DCF and flow to
    equity,
    IDW S 1 Ertragswert (Bundesbank base rate, Tax-CAPM), economic profit, trading multiples with the
    DVFA forecast-year
    rule, betas, net-debt bridge, benchmarks (KPMG 2024, IDW FAUB) and a football field. POST the same
    path to override inputs.

    Args:
        key (str):
        valuation_date (Union[None, Unset, datetime.date]):
        multiple_method (Union[Unset,
            ValuationWorkbenchV1CompaniesKeyValuationWorkbenchGetMultipleMethod]):  Default:
            ValuationWorkbenchV1CompaniesKeyValuationWorkbenchGetMultipleMethod.MEDIAN.
        beta_source (Union[None, Unset,
            ValuationWorkbenchV1CompaniesKeyValuationWorkbenchGetBetaSourceType0]):
        terminal_growth (Union[None, Unset, float]):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Any, Problem]]
     """


    kwargs = _get_kwargs(
        key=key,
valuation_date=valuation_date,
multiple_method=multiple_method,
beta_source=beta_source,
terminal_growth=terminal_growth,

    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)

def sync(
    key: str,
    *,
    client: Union[AuthenticatedClient, Client],
    valuation_date: Union[None, Unset, datetime.date] = UNSET,
    multiple_method: Union[Unset, ValuationWorkbenchV1CompaniesKeyValuationWorkbenchGetMultipleMethod] = ValuationWorkbenchV1CompaniesKeyValuationWorkbenchGetMultipleMethod.MEDIAN,
    beta_source: Union[None, Unset, ValuationWorkbenchV1CompaniesKeyValuationWorkbenchGetBetaSourceType0] = UNSET,
    terminal_growth: Union[None, Unset, float] = UNSET,

) -> Optional[Union[Any, Problem]]:
    """ Valuation Workbench

     Standards-transparent valuation with default inputs: three-statement model, entity DCF and flow to
    equity,
    IDW S 1 Ertragswert (Bundesbank base rate, Tax-CAPM), economic profit, trading multiples with the
    DVFA forecast-year
    rule, betas, net-debt bridge, benchmarks (KPMG 2024, IDW FAUB) and a football field. POST the same
    path to override inputs.

    Args:
        key (str):
        valuation_date (Union[None, Unset, datetime.date]):
        multiple_method (Union[Unset,
            ValuationWorkbenchV1CompaniesKeyValuationWorkbenchGetMultipleMethod]):  Default:
            ValuationWorkbenchV1CompaniesKeyValuationWorkbenchGetMultipleMethod.MEDIAN.
        beta_source (Union[None, Unset,
            ValuationWorkbenchV1CompaniesKeyValuationWorkbenchGetBetaSourceType0]):
        terminal_growth (Union[None, Unset, float]):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Any, Problem]
     """


    return sync_detailed(
        key=key,
client=client,
valuation_date=valuation_date,
multiple_method=multiple_method,
beta_source=beta_source,
terminal_growth=terminal_growth,

    ).parsed

async def asyncio_detailed(
    key: str,
    *,
    client: Union[AuthenticatedClient, Client],
    valuation_date: Union[None, Unset, datetime.date] = UNSET,
    multiple_method: Union[Unset, ValuationWorkbenchV1CompaniesKeyValuationWorkbenchGetMultipleMethod] = ValuationWorkbenchV1CompaniesKeyValuationWorkbenchGetMultipleMethod.MEDIAN,
    beta_source: Union[None, Unset, ValuationWorkbenchV1CompaniesKeyValuationWorkbenchGetBetaSourceType0] = UNSET,
    terminal_growth: Union[None, Unset, float] = UNSET,

) -> Response[Union[Any, Problem]]:
    """ Valuation Workbench

     Standards-transparent valuation with default inputs: three-statement model, entity DCF and flow to
    equity,
    IDW S 1 Ertragswert (Bundesbank base rate, Tax-CAPM), economic profit, trading multiples with the
    DVFA forecast-year
    rule, betas, net-debt bridge, benchmarks (KPMG 2024, IDW FAUB) and a football field. POST the same
    path to override inputs.

    Args:
        key (str):
        valuation_date (Union[None, Unset, datetime.date]):
        multiple_method (Union[Unset,
            ValuationWorkbenchV1CompaniesKeyValuationWorkbenchGetMultipleMethod]):  Default:
            ValuationWorkbenchV1CompaniesKeyValuationWorkbenchGetMultipleMethod.MEDIAN.
        beta_source (Union[None, Unset,
            ValuationWorkbenchV1CompaniesKeyValuationWorkbenchGetBetaSourceType0]):
        terminal_growth (Union[None, Unset, float]):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Any, Problem]]
     """


    kwargs = _get_kwargs(
        key=key,
valuation_date=valuation_date,
multiple_method=multiple_method,
beta_source=beta_source,
terminal_growth=terminal_growth,

    )

    response = await client.get_async_httpx_client().request(
        **kwargs
    )

    return _build_response(client=client, response=response)

async def asyncio(
    key: str,
    *,
    client: Union[AuthenticatedClient, Client],
    valuation_date: Union[None, Unset, datetime.date] = UNSET,
    multiple_method: Union[Unset, ValuationWorkbenchV1CompaniesKeyValuationWorkbenchGetMultipleMethod] = ValuationWorkbenchV1CompaniesKeyValuationWorkbenchGetMultipleMethod.MEDIAN,
    beta_source: Union[None, Unset, ValuationWorkbenchV1CompaniesKeyValuationWorkbenchGetBetaSourceType0] = UNSET,
    terminal_growth: Union[None, Unset, float] = UNSET,

) -> Optional[Union[Any, Problem]]:
    """ Valuation Workbench

     Standards-transparent valuation with default inputs: three-statement model, entity DCF and flow to
    equity,
    IDW S 1 Ertragswert (Bundesbank base rate, Tax-CAPM), economic profit, trading multiples with the
    DVFA forecast-year
    rule, betas, net-debt bridge, benchmarks (KPMG 2024, IDW FAUB) and a football field. POST the same
    path to override inputs.

    Args:
        key (str):
        valuation_date (Union[None, Unset, datetime.date]):
        multiple_method (Union[Unset,
            ValuationWorkbenchV1CompaniesKeyValuationWorkbenchGetMultipleMethod]):  Default:
            ValuationWorkbenchV1CompaniesKeyValuationWorkbenchGetMultipleMethod.MEDIAN.
        beta_source (Union[None, Unset,
            ValuationWorkbenchV1CompaniesKeyValuationWorkbenchGetBetaSourceType0]):
        terminal_growth (Union[None, Unset, float]):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Any, Problem]
     """


    return (await asyncio_detailed(
        key=key,
client=client,
valuation_date=valuation_date,
multiple_method=multiple_method,
beta_source=beta_source,
terminal_growth=terminal_growth,

    )).parsed
