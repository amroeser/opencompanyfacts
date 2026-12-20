from http import HTTPStatus
from typing import Any, Optional, Union, cast

import httpx

from ...client import AuthenticatedClient, Client
from ...types import Response, UNSET
from ... import errors

from ...models.problem import Problem
from ...models.research_checklist_v1_research_checklist_post_rep import ResearchChecklistV1ResearchChecklistPostRep
from typing import cast



def _get_kwargs(
    *,
    body: ResearchChecklistV1ResearchChecklistPostRep,

) -> dict[str, Any]:
    headers: dict[str, Any] = {}


    

    

    _kwargs: dict[str, Any] = {
        "method": "post",
        "url": "/v1/research/checklist",
    }

    _body = body.to_dict()


    _kwargs["json"] = _body
    headers["Content-Type"] = "application/json"

    _kwargs["headers"] = headers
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
    *,
    client: Union[AuthenticatedClient, Client],
    body: ResearchChecklistV1ResearchChecklistPostRep,

) -> Response[Union[Any, Problem]]:
    """ Research Checklist

     DVFA compliance checklist with a weighted completeness score (stateless: nothing is stored).

    Args:
        body (ResearchChecklistV1ResearchChecklistPostRep): Report JSON as stored by the report
            builder

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Any, Problem]]
     """


    kwargs = _get_kwargs(
        body=body,

    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)

def sync(
    *,
    client: Union[AuthenticatedClient, Client],
    body: ResearchChecklistV1ResearchChecklistPostRep,

) -> Optional[Union[Any, Problem]]:
    """ Research Checklist

     DVFA compliance checklist with a weighted completeness score (stateless: nothing is stored).

    Args:
        body (ResearchChecklistV1ResearchChecklistPostRep): Report JSON as stored by the report
            builder

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Any, Problem]
     """


    return sync_detailed(
        client=client,
body=body,

    ).parsed

async def asyncio_detailed(
    *,
    client: Union[AuthenticatedClient, Client],
    body: ResearchChecklistV1ResearchChecklistPostRep,

) -> Response[Union[Any, Problem]]:
    """ Research Checklist

     DVFA compliance checklist with a weighted completeness score (stateless: nothing is stored).

    Args:
        body (ResearchChecklistV1ResearchChecklistPostRep): Report JSON as stored by the report
            builder

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Any, Problem]]
     """


    kwargs = _get_kwargs(
        body=body,

    )

    response = await client.get_async_httpx_client().request(
        **kwargs
    )

    return _build_response(client=client, response=response)

async def asyncio(
    *,
    client: Union[AuthenticatedClient, Client],
    body: ResearchChecklistV1ResearchChecklistPostRep,

) -> Optional[Union[Any, Problem]]:
    """ Research Checklist

     DVFA compliance checklist with a weighted completeness score (stateless: nothing is stored).

    Args:
        body (ResearchChecklistV1ResearchChecklistPostRep): Report JSON as stored by the report
            builder

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Any, Problem]
     """


    return (await asyncio_detailed(
        client=client,
body=body,

    )).parsed
