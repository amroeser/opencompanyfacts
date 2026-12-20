from http import HTTPStatus
from typing import Any, Optional, Union, cast

import httpx

from ...client import AuthenticatedClient, Client
from ...types import Response, UNSET
from ... import errors

from ...models.problem import Problem
from ...models.search_hit_v3 import SearchHitV3
from ...types import UNSET, Unset
from typing import cast
from typing import cast, Union
from typing import Union



def _get_kwargs(
    *,
    q: str,
    mode: Union[Unset, str] = 'hybrid',
    company: Union[None, Unset, str] = UNSET,
    type_: Union[None, Unset, str] = UNSET,
    country: Union[None, Unset, list[str]] = UNSET,
    from_: Union[None, Unset, str] = UNSET,
    to: Union[None, Unset, str] = UNSET,
    k: Union[Unset, int] = 10,

) -> dict[str, Any]:
    

    

    params: dict[str, Any] = {}

    params["q"] = q

    params["mode"] = mode

    json_company: Union[None, Unset, str]
    if isinstance(company, Unset):
        json_company = UNSET
    else:
        json_company = company
    params["company"] = json_company

    json_type_: Union[None, Unset, str]
    if isinstance(type_, Unset):
        json_type_ = UNSET
    else:
        json_type_ = type_
    params["type"] = json_type_

    json_country: Union[None, Unset, list[str]]
    if isinstance(country, Unset):
        json_country = UNSET
    elif isinstance(country, list):
        json_country = country


    else:
        json_country = country
    params["country"] = json_country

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

    params["k"] = k


    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}


    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/v1/search",
        "params": params,
    }


    return _kwargs


def _parse_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Optional[Union[Problem, list['SearchHitV3']]]:
    if response.status_code == 200:
        response_200 = []
        _response_200 = response.json()
        for response_200_item_data in (_response_200):
            response_200_item = SearchHitV3.from_dict(response_200_item_data)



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


def _build_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Response[Union[Problem, list['SearchHitV3']]]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    *,
    client: Union[AuthenticatedClient, Client],
    q: str,
    mode: Union[Unset, str] = 'hybrid',
    company: Union[None, Unset, str] = UNSET,
    type_: Union[None, Unset, str] = UNSET,
    country: Union[None, Unset, list[str]] = UNSET,
    from_: Union[None, Unset, str] = UNSET,
    to: Union[None, Unset, str] = UNSET,
    k: Union[Unset, int] = 10,

) -> Response[Union[Problem, list['SearchHitV3']]]:
    """ Search

     Passage search over filing text.

    - `hybrid` (default): full-text (English stemming + exact words) and multilingual vectors, fused by
      reciprocal rank (RRF, k=60). Falls back to `text` while no embeddings exist.
    - `text`: full-text only. `vector`: semantic only (finds paraphrases and other languages).
    Filters: company (UUID), type (code, e.g. AR), country (ISO-2, repeat or comma list), from/to
    (release date).

    Args:
        q (str):
        mode (Union[Unset, str]):  Default: 'hybrid'.
        company (Union[None, Unset, str]):
        type_ (Union[None, Unset, str]):
        country (Union[None, Unset, list[str]]):
        from_ (Union[None, Unset, str]):
        to (Union[None, Unset, str]):
        k (Union[Unset, int]):  Default: 10.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Problem, list['SearchHitV3']]]
     """


    kwargs = _get_kwargs(
        q=q,
mode=mode,
company=company,
type_=type_,
country=country,
from_=from_,
to=to,
k=k,

    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)

def sync(
    *,
    client: Union[AuthenticatedClient, Client],
    q: str,
    mode: Union[Unset, str] = 'hybrid',
    company: Union[None, Unset, str] = UNSET,
    type_: Union[None, Unset, str] = UNSET,
    country: Union[None, Unset, list[str]] = UNSET,
    from_: Union[None, Unset, str] = UNSET,
    to: Union[None, Unset, str] = UNSET,
    k: Union[Unset, int] = 10,

) -> Optional[Union[Problem, list['SearchHitV3']]]:
    """ Search

     Passage search over filing text.

    - `hybrid` (default): full-text (English stemming + exact words) and multilingual vectors, fused by
      reciprocal rank (RRF, k=60). Falls back to `text` while no embeddings exist.
    - `text`: full-text only. `vector`: semantic only (finds paraphrases and other languages).
    Filters: company (UUID), type (code, e.g. AR), country (ISO-2, repeat or comma list), from/to
    (release date).

    Args:
        q (str):
        mode (Union[Unset, str]):  Default: 'hybrid'.
        company (Union[None, Unset, str]):
        type_ (Union[None, Unset, str]):
        country (Union[None, Unset, list[str]]):
        from_ (Union[None, Unset, str]):
        to (Union[None, Unset, str]):
        k (Union[Unset, int]):  Default: 10.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Problem, list['SearchHitV3']]
     """


    return sync_detailed(
        client=client,
q=q,
mode=mode,
company=company,
type_=type_,
country=country,
from_=from_,
to=to,
k=k,

    ).parsed

async def asyncio_detailed(
    *,
    client: Union[AuthenticatedClient, Client],
    q: str,
    mode: Union[Unset, str] = 'hybrid',
    company: Union[None, Unset, str] = UNSET,
    type_: Union[None, Unset, str] = UNSET,
    country: Union[None, Unset, list[str]] = UNSET,
    from_: Union[None, Unset, str] = UNSET,
    to: Union[None, Unset, str] = UNSET,
    k: Union[Unset, int] = 10,

) -> Response[Union[Problem, list['SearchHitV3']]]:
    """ Search

     Passage search over filing text.

    - `hybrid` (default): full-text (English stemming + exact words) and multilingual vectors, fused by
      reciprocal rank (RRF, k=60). Falls back to `text` while no embeddings exist.
    - `text`: full-text only. `vector`: semantic only (finds paraphrases and other languages).
    Filters: company (UUID), type (code, e.g. AR), country (ISO-2, repeat or comma list), from/to
    (release date).

    Args:
        q (str):
        mode (Union[Unset, str]):  Default: 'hybrid'.
        company (Union[None, Unset, str]):
        type_ (Union[None, Unset, str]):
        country (Union[None, Unset, list[str]]):
        from_ (Union[None, Unset, str]):
        to (Union[None, Unset, str]):
        k (Union[Unset, int]):  Default: 10.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Problem, list['SearchHitV3']]]
     """


    kwargs = _get_kwargs(
        q=q,
mode=mode,
company=company,
type_=type_,
country=country,
from_=from_,
to=to,
k=k,

    )

    response = await client.get_async_httpx_client().request(
        **kwargs
    )

    return _build_response(client=client, response=response)

async def asyncio(
    *,
    client: Union[AuthenticatedClient, Client],
    q: str,
    mode: Union[Unset, str] = 'hybrid',
    company: Union[None, Unset, str] = UNSET,
    type_: Union[None, Unset, str] = UNSET,
    country: Union[None, Unset, list[str]] = UNSET,
    from_: Union[None, Unset, str] = UNSET,
    to: Union[None, Unset, str] = UNSET,
    k: Union[Unset, int] = 10,

) -> Optional[Union[Problem, list['SearchHitV3']]]:
    """ Search

     Passage search over filing text.

    - `hybrid` (default): full-text (English stemming + exact words) and multilingual vectors, fused by
      reciprocal rank (RRF, k=60). Falls back to `text` while no embeddings exist.
    - `text`: full-text only. `vector`: semantic only (finds paraphrases and other languages).
    Filters: company (UUID), type (code, e.g. AR), country (ISO-2, repeat or comma list), from/to
    (release date).

    Args:
        q (str):
        mode (Union[Unset, str]):  Default: 'hybrid'.
        company (Union[None, Unset, str]):
        type_ (Union[None, Unset, str]):
        country (Union[None, Unset, list[str]]):
        from_ (Union[None, Unset, str]):
        to (Union[None, Unset, str]):
        k (Union[Unset, int]):  Default: 10.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Problem, list['SearchHitV3']]
     """


    return (await asyncio_detailed(
        client=client,
q=q,
mode=mode,
company=company,
type_=type_,
country=country,
from_=from_,
to=to,
k=k,

    )).parsed
