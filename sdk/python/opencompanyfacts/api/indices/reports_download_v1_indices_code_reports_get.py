from http import HTTPStatus
from typing import Any, Optional, Union, cast

import httpx

from ...client import AuthenticatedClient, Client
from ...types import Response, UNSET
from ... import errors

from ...models.problem import Problem
from ...models.reports_download_v1_indices_code_reports_get_content import ReportsDownloadV1IndicesCodeReportsGetContent
from ...models.reports_download_v1_indices_code_reports_get_format import ReportsDownloadV1IndicesCodeReportsGetFormat
from ...types import UNSET, Unset
from typing import cast
from typing import Union



def _get_kwargs(
    code: str,
    *,
    fiscal_year: int,
    content: Union[Unset, ReportsDownloadV1IndicesCodeReportsGetContent] = ReportsDownloadV1IndicesCodeReportsGetContent.ALL,
    format_: Union[Unset, ReportsDownloadV1IndicesCodeReportsGetFormat] = ReportsDownloadV1IndicesCodeReportsGetFormat.ZIP,
    include_issuer_text: Union[Unset, bool] = False,

) -> dict[str, Any]:
    

    

    params: dict[str, Any] = {}

    params["fiscal_year"] = fiscal_year

    json_content: Union[Unset, str] = UNSET
    if not isinstance(content, Unset):
        json_content = content.value

    params["content"] = json_content

    json_format_: Union[Unset, str] = UNSET
    if not isinstance(format_, Unset):
        json_format_ = format_.value

    params["format"] = json_format_

    params["include_issuer_text"] = include_issuer_text


    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}


    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/v1/indices/{code}/reports".format(code=code,),
        "params": params,
    }


    return _kwargs


def _parse_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Optional[Union[Any, Problem]]:
    if response.status_code == 200:
        response_200 = cast(Any, None)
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
    code: str,
    *,
    client: Union[AuthenticatedClient, Client],
    fiscal_year: int,
    content: Union[Unset, ReportsDownloadV1IndicesCodeReportsGetContent] = ReportsDownloadV1IndicesCodeReportsGetContent.ALL,
    format_: Union[Unset, ReportsDownloadV1IndicesCodeReportsGetFormat] = ReportsDownloadV1IndicesCodeReportsGetFormat.ZIP,
    include_issuer_text: Union[Unset, bool] = False,

) -> Response[Union[Any, Problem]]:
    """ Reports Download

     All annual reports of the index members for one fiscal year. `format=csv` returns the manifest
    alone.

    Args:
        code (str):
        fiscal_year (int):
        content (Union[Unset, ReportsDownloadV1IndicesCodeReportsGetContent]):  Default:
            ReportsDownloadV1IndicesCodeReportsGetContent.ALL.
        format_ (Union[Unset, ReportsDownloadV1IndicesCodeReportsGetFormat]):  Default:
            ReportsDownloadV1IndicesCodeReportsGetFormat.ZIP.
        include_issuer_text (Union[Unset, bool]): local research mode only Default: False.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Any, Problem]]
     """


    kwargs = _get_kwargs(
        code=code,
fiscal_year=fiscal_year,
content=content,
format_=format_,
include_issuer_text=include_issuer_text,

    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)

def sync(
    code: str,
    *,
    client: Union[AuthenticatedClient, Client],
    fiscal_year: int,
    content: Union[Unset, ReportsDownloadV1IndicesCodeReportsGetContent] = ReportsDownloadV1IndicesCodeReportsGetContent.ALL,
    format_: Union[Unset, ReportsDownloadV1IndicesCodeReportsGetFormat] = ReportsDownloadV1IndicesCodeReportsGetFormat.ZIP,
    include_issuer_text: Union[Unset, bool] = False,

) -> Optional[Union[Any, Problem]]:
    """ Reports Download

     All annual reports of the index members for one fiscal year. `format=csv` returns the manifest
    alone.

    Args:
        code (str):
        fiscal_year (int):
        content (Union[Unset, ReportsDownloadV1IndicesCodeReportsGetContent]):  Default:
            ReportsDownloadV1IndicesCodeReportsGetContent.ALL.
        format_ (Union[Unset, ReportsDownloadV1IndicesCodeReportsGetFormat]):  Default:
            ReportsDownloadV1IndicesCodeReportsGetFormat.ZIP.
        include_issuer_text (Union[Unset, bool]): local research mode only Default: False.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Any, Problem]
     """


    return sync_detailed(
        code=code,
client=client,
fiscal_year=fiscal_year,
content=content,
format_=format_,
include_issuer_text=include_issuer_text,

    ).parsed

async def asyncio_detailed(
    code: str,
    *,
    client: Union[AuthenticatedClient, Client],
    fiscal_year: int,
    content: Union[Unset, ReportsDownloadV1IndicesCodeReportsGetContent] = ReportsDownloadV1IndicesCodeReportsGetContent.ALL,
    format_: Union[Unset, ReportsDownloadV1IndicesCodeReportsGetFormat] = ReportsDownloadV1IndicesCodeReportsGetFormat.ZIP,
    include_issuer_text: Union[Unset, bool] = False,

) -> Response[Union[Any, Problem]]:
    """ Reports Download

     All annual reports of the index members for one fiscal year. `format=csv` returns the manifest
    alone.

    Args:
        code (str):
        fiscal_year (int):
        content (Union[Unset, ReportsDownloadV1IndicesCodeReportsGetContent]):  Default:
            ReportsDownloadV1IndicesCodeReportsGetContent.ALL.
        format_ (Union[Unset, ReportsDownloadV1IndicesCodeReportsGetFormat]):  Default:
            ReportsDownloadV1IndicesCodeReportsGetFormat.ZIP.
        include_issuer_text (Union[Unset, bool]): local research mode only Default: False.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Any, Problem]]
     """


    kwargs = _get_kwargs(
        code=code,
fiscal_year=fiscal_year,
content=content,
format_=format_,
include_issuer_text=include_issuer_text,

    )

    response = await client.get_async_httpx_client().request(
        **kwargs
    )

    return _build_response(client=client, response=response)

async def asyncio(
    code: str,
    *,
    client: Union[AuthenticatedClient, Client],
    fiscal_year: int,
    content: Union[Unset, ReportsDownloadV1IndicesCodeReportsGetContent] = ReportsDownloadV1IndicesCodeReportsGetContent.ALL,
    format_: Union[Unset, ReportsDownloadV1IndicesCodeReportsGetFormat] = ReportsDownloadV1IndicesCodeReportsGetFormat.ZIP,
    include_issuer_text: Union[Unset, bool] = False,

) -> Optional[Union[Any, Problem]]:
    """ Reports Download

     All annual reports of the index members for one fiscal year. `format=csv` returns the manifest
    alone.

    Args:
        code (str):
        fiscal_year (int):
        content (Union[Unset, ReportsDownloadV1IndicesCodeReportsGetContent]):  Default:
            ReportsDownloadV1IndicesCodeReportsGetContent.ALL.
        format_ (Union[Unset, ReportsDownloadV1IndicesCodeReportsGetFormat]):  Default:
            ReportsDownloadV1IndicesCodeReportsGetFormat.ZIP.
        include_issuer_text (Union[Unset, bool]): local research mode only Default: False.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Any, Problem]
     """


    return (await asyncio_detailed(
        code=code,
client=client,
fiscal_year=fiscal_year,
content=content,
format_=format_,
include_issuer_text=include_issuer_text,

    )).parsed
