from http import HTTPStatus
from typing import Any, Optional, Union, cast

import httpx

from ...client import AuthenticatedClient, Client
from ...types import Response, UNSET
from ... import errors

from ...models.decision_support_v1_companies_key_decision_support_get_profile import DecisionSupportV1CompaniesKeyDecisionSupportGetProfile
from ...models.problem import Problem
from ...types import UNSET, Unset
from typing import cast
from typing import Union



def _get_kwargs(
    key: str,
    *,
    profile: Union[Unset, DecisionSupportV1CompaniesKeyDecisionSupportGetProfile] = DecisionSupportV1CompaniesKeyDecisionSupportGetProfile.NEUTRAL,
    llm: Union[Unset, bool] = False,

) -> dict[str, Any]:
    

    

    params: dict[str, Any] = {}

    json_profile: Union[Unset, str] = UNSET
    if not isinstance(profile, Unset):
        json_profile = profile.value

    params["profile"] = json_profile

    params["llm"] = llm


    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}


    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/v1/companies/{key}/decision-support".format(key=key,),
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
    profile: Union[Unset, DecisionSupportV1CompaniesKeyDecisionSupportGetProfile] = DecisionSupportV1CompaniesKeyDecisionSupportGetProfile.NEUTRAL,
    llm: Union[Unset, bool] = False,

) -> Response[Union[Any, Problem]]:
    """ Decision Support

     Full decision-support result: category scores (0-100), weighted total for the profile, risk fit,
    category outputs with sources, EGARCH VaR and backtest, hedging coverage with report passages,
    sentiment.

    Args:
        key (str):
        profile (Union[Unset, DecisionSupportV1CompaniesKeyDecisionSupportGetProfile]):  Default:
            DecisionSupportV1CompaniesKeyDecisionSupportGetProfile.NEUTRAL.
        llm (Union[Unset, bool]): add the optional LLM summary Default: False.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Any, Problem]]
     """


    kwargs = _get_kwargs(
        key=key,
profile=profile,
llm=llm,

    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)

def sync(
    key: str,
    *,
    client: Union[AuthenticatedClient, Client],
    profile: Union[Unset, DecisionSupportV1CompaniesKeyDecisionSupportGetProfile] = DecisionSupportV1CompaniesKeyDecisionSupportGetProfile.NEUTRAL,
    llm: Union[Unset, bool] = False,

) -> Optional[Union[Any, Problem]]:
    """ Decision Support

     Full decision-support result: category scores (0-100), weighted total for the profile, risk fit,
    category outputs with sources, EGARCH VaR and backtest, hedging coverage with report passages,
    sentiment.

    Args:
        key (str):
        profile (Union[Unset, DecisionSupportV1CompaniesKeyDecisionSupportGetProfile]):  Default:
            DecisionSupportV1CompaniesKeyDecisionSupportGetProfile.NEUTRAL.
        llm (Union[Unset, bool]): add the optional LLM summary Default: False.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Any, Problem]
     """


    return sync_detailed(
        key=key,
client=client,
profile=profile,
llm=llm,

    ).parsed

async def asyncio_detailed(
    key: str,
    *,
    client: Union[AuthenticatedClient, Client],
    profile: Union[Unset, DecisionSupportV1CompaniesKeyDecisionSupportGetProfile] = DecisionSupportV1CompaniesKeyDecisionSupportGetProfile.NEUTRAL,
    llm: Union[Unset, bool] = False,

) -> Response[Union[Any, Problem]]:
    """ Decision Support

     Full decision-support result: category scores (0-100), weighted total for the profile, risk fit,
    category outputs with sources, EGARCH VaR and backtest, hedging coverage with report passages,
    sentiment.

    Args:
        key (str):
        profile (Union[Unset, DecisionSupportV1CompaniesKeyDecisionSupportGetProfile]):  Default:
            DecisionSupportV1CompaniesKeyDecisionSupportGetProfile.NEUTRAL.
        llm (Union[Unset, bool]): add the optional LLM summary Default: False.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Any, Problem]]
     """


    kwargs = _get_kwargs(
        key=key,
profile=profile,
llm=llm,

    )

    response = await client.get_async_httpx_client().request(
        **kwargs
    )

    return _build_response(client=client, response=response)

async def asyncio(
    key: str,
    *,
    client: Union[AuthenticatedClient, Client],
    profile: Union[Unset, DecisionSupportV1CompaniesKeyDecisionSupportGetProfile] = DecisionSupportV1CompaniesKeyDecisionSupportGetProfile.NEUTRAL,
    llm: Union[Unset, bool] = False,

) -> Optional[Union[Any, Problem]]:
    """ Decision Support

     Full decision-support result: category scores (0-100), weighted total for the profile, risk fit,
    category outputs with sources, EGARCH VaR and backtest, hedging coverage with report passages,
    sentiment.

    Args:
        key (str):
        profile (Union[Unset, DecisionSupportV1CompaniesKeyDecisionSupportGetProfile]):  Default:
            DecisionSupportV1CompaniesKeyDecisionSupportGetProfile.NEUTRAL.
        llm (Union[Unset, bool]): add the optional LLM summary Default: False.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Any, Problem]
     """


    return (await asyncio_detailed(
        key=key,
client=client,
profile=profile,
llm=llm,

    )).parsed
