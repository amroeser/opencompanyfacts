from http import HTTPStatus
from typing import Any, Optional, Union, cast

import httpx

from ...client import AuthenticatedClient, Client
from ...types import Response, UNSET
from ... import errors

from ...models.kpis_reported import KpisReported
from ...models.problem import Problem
from ...types import UNSET, Unset
from typing import cast
from typing import cast, Union
from typing import Union



def _get_kwargs(
    key: str,
    *,
    code: Union[None, Unset, list[str]] = UNSET,
    from_year: Union[None, Unset, int] = UNSET,
    to_year: Union[None, Unset, int] = UNSET,

) -> dict[str, Any]:
    

    

    params: dict[str, Any] = {}

    json_code: Union[None, Unset, list[str]]
    if isinstance(code, Unset):
        json_code = UNSET
    elif isinstance(code, list):
        json_code = code


    else:
        json_code = code
    params["code"] = json_code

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


    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}


    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/v1/companies/{key}/kpis-reported".format(key=key,),
        "params": params,
    }


    return _kwargs


def _parse_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Optional[Union[KpisReported, Problem]]:
    if response.status_code == 200:
        response_200 = KpisReported.from_dict(response.json())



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


def _build_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Response[Union[KpisReported, Problem]]:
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
    code: Union[None, Unset, list[str]] = UNSET,
    from_year: Union[None, Unset, int] = UNSET,
    to_year: Union[None, Unset, int] = UNSET,

) -> Response[Union[KpisReported, Problem]]:
    """ Kpis Reported

     Best value per KPI and fiscal year. Several tables often show the same KPI (summary, notes, multi-
    year
    overview); the value printed most often wins, ties go to higher confidence. Where a standardised
    XBRL value
    exists, a matching candidate wins and the cross-check result is reported.

    Args:
        key (str):
        code (Union[None, Unset, list[str]]):
        from_year (Union[None, Unset, int]):
        to_year (Union[None, Unset, int]):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[KpisReported, Problem]]
     """


    kwargs = _get_kwargs(
        key=key,
code=code,
from_year=from_year,
to_year=to_year,

    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)

def sync(
    key: str,
    *,
    client: Union[AuthenticatedClient, Client],
    code: Union[None, Unset, list[str]] = UNSET,
    from_year: Union[None, Unset, int] = UNSET,
    to_year: Union[None, Unset, int] = UNSET,

) -> Optional[Union[KpisReported, Problem]]:
    """ Kpis Reported

     Best value per KPI and fiscal year. Several tables often show the same KPI (summary, notes, multi-
    year
    overview); the value printed most often wins, ties go to higher confidence. Where a standardised
    XBRL value
    exists, a matching candidate wins and the cross-check result is reported.

    Args:
        key (str):
        code (Union[None, Unset, list[str]]):
        from_year (Union[None, Unset, int]):
        to_year (Union[None, Unset, int]):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[KpisReported, Problem]
     """


    return sync_detailed(
        key=key,
client=client,
code=code,
from_year=from_year,
to_year=to_year,

    ).parsed

async def asyncio_detailed(
    key: str,
    *,
    client: Union[AuthenticatedClient, Client],
    code: Union[None, Unset, list[str]] = UNSET,
    from_year: Union[None, Unset, int] = UNSET,
    to_year: Union[None, Unset, int] = UNSET,

) -> Response[Union[KpisReported, Problem]]:
    """ Kpis Reported

     Best value per KPI and fiscal year. Several tables often show the same KPI (summary, notes, multi-
    year
    overview); the value printed most often wins, ties go to higher confidence. Where a standardised
    XBRL value
    exists, a matching candidate wins and the cross-check result is reported.

    Args:
        key (str):
        code (Union[None, Unset, list[str]]):
        from_year (Union[None, Unset, int]):
        to_year (Union[None, Unset, int]):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[KpisReported, Problem]]
     """


    kwargs = _get_kwargs(
        key=key,
code=code,
from_year=from_year,
to_year=to_year,

    )

    response = await client.get_async_httpx_client().request(
        **kwargs
    )

    return _build_response(client=client, response=response)

async def asyncio(
    key: str,
    *,
    client: Union[AuthenticatedClient, Client],
    code: Union[None, Unset, list[str]] = UNSET,
    from_year: Union[None, Unset, int] = UNSET,
    to_year: Union[None, Unset, int] = UNSET,

) -> Optional[Union[KpisReported, Problem]]:
    """ Kpis Reported

     Best value per KPI and fiscal year. Several tables often show the same KPI (summary, notes, multi-
    year
    overview); the value printed most often wins, ties go to higher confidence. Where a standardised
    XBRL value
    exists, a matching candidate wins and the cross-check result is reported.

    Args:
        key (str):
        code (Union[None, Unset, list[str]]):
        from_year (Union[None, Unset, int]):
        to_year (Union[None, Unset, int]):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[KpisReported, Problem]
     """


    return (await asyncio_detailed(
        key=key,
client=client,
code=code,
from_year=from_year,
to_year=to_year,

    )).parsed
