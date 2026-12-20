from http import HTTPStatus
from typing import Any, Optional, Union, cast

import httpx

from ...client import AuthenticatedClient, Client
from ...types import Response, UNSET
from ... import errors

from ...models.delivery import Delivery
from ...models.list_deliveries_v1_admin_webhooks_webhook_id_deliveries_get_status_type_0 import ListDeliveriesV1AdminWebhooksWebhookIdDeliveriesGetStatusType0
from ...models.problem import Problem
from ...types import UNSET, Unset
from typing import cast
from typing import cast, Union
from typing import Union



def _get_kwargs(
    webhook_id: str,
    *,
    status: Union[ListDeliveriesV1AdminWebhooksWebhookIdDeliveriesGetStatusType0, None, Unset] = UNSET,
    limit: Union[Unset, int] = 50,
    offset: Union[Unset, int] = 0,

) -> dict[str, Any]:
    

    

    params: dict[str, Any] = {}

    json_status: Union[None, Unset, str]
    if isinstance(status, Unset):
        json_status = UNSET
    elif isinstance(status, ListDeliveriesV1AdminWebhooksWebhookIdDeliveriesGetStatusType0):
        json_status = status.value
    else:
        json_status = status
    params["status"] = json_status

    params["limit"] = limit

    params["offset"] = offset


    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}


    _kwargs: dict[str, Any] = {
        "method": "get",
        "url": "/v1/admin/webhooks/{webhook_id}/deliveries".format(webhook_id=webhook_id,),
        "params": params,
    }


    return _kwargs


def _parse_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Optional[Union[Problem, list['Delivery']]]:
    if response.status_code == 200:
        response_200 = []
        _response_200 = response.json()
        for response_200_item_data in (_response_200):
            response_200_item = Delivery.from_dict(response_200_item_data)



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


def _build_response(*, client: Union[AuthenticatedClient, Client], response: httpx.Response) -> Response[Union[Problem, list['Delivery']]]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    webhook_id: str,
    *,
    client: AuthenticatedClient,
    status: Union[ListDeliveriesV1AdminWebhooksWebhookIdDeliveriesGetStatusType0, None, Unset] = UNSET,
    limit: Union[Unset, int] = 50,
    offset: Union[Unset, int] = 0,

) -> Response[Union[Problem, list['Delivery']]]:
    """ List Deliveries

    Args:
        webhook_id (str):
        status (Union[ListDeliveriesV1AdminWebhooksWebhookIdDeliveriesGetStatusType0, None,
            Unset]):
        limit (Union[Unset, int]):  Default: 50.
        offset (Union[Unset, int]):  Default: 0.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Problem, list['Delivery']]]
     """


    kwargs = _get_kwargs(
        webhook_id=webhook_id,
status=status,
limit=limit,
offset=offset,

    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)

def sync(
    webhook_id: str,
    *,
    client: AuthenticatedClient,
    status: Union[ListDeliveriesV1AdminWebhooksWebhookIdDeliveriesGetStatusType0, None, Unset] = UNSET,
    limit: Union[Unset, int] = 50,
    offset: Union[Unset, int] = 0,

) -> Optional[Union[Problem, list['Delivery']]]:
    """ List Deliveries

    Args:
        webhook_id (str):
        status (Union[ListDeliveriesV1AdminWebhooksWebhookIdDeliveriesGetStatusType0, None,
            Unset]):
        limit (Union[Unset, int]):  Default: 50.
        offset (Union[Unset, int]):  Default: 0.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Problem, list['Delivery']]
     """


    return sync_detailed(
        webhook_id=webhook_id,
client=client,
status=status,
limit=limit,
offset=offset,

    ).parsed

async def asyncio_detailed(
    webhook_id: str,
    *,
    client: AuthenticatedClient,
    status: Union[ListDeliveriesV1AdminWebhooksWebhookIdDeliveriesGetStatusType0, None, Unset] = UNSET,
    limit: Union[Unset, int] = 50,
    offset: Union[Unset, int] = 0,

) -> Response[Union[Problem, list['Delivery']]]:
    """ List Deliveries

    Args:
        webhook_id (str):
        status (Union[ListDeliveriesV1AdminWebhooksWebhookIdDeliveriesGetStatusType0, None,
            Unset]):
        limit (Union[Unset, int]):  Default: 50.
        offset (Union[Unset, int]):  Default: 0.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Problem, list['Delivery']]]
     """


    kwargs = _get_kwargs(
        webhook_id=webhook_id,
status=status,
limit=limit,
offset=offset,

    )

    response = await client.get_async_httpx_client().request(
        **kwargs
    )

    return _build_response(client=client, response=response)

async def asyncio(
    webhook_id: str,
    *,
    client: AuthenticatedClient,
    status: Union[ListDeliveriesV1AdminWebhooksWebhookIdDeliveriesGetStatusType0, None, Unset] = UNSET,
    limit: Union[Unset, int] = 50,
    offset: Union[Unset, int] = 0,

) -> Optional[Union[Problem, list['Delivery']]]:
    """ List Deliveries

    Args:
        webhook_id (str):
        status (Union[ListDeliveriesV1AdminWebhooksWebhookIdDeliveriesGetStatusType0, None,
            Unset]):
        limit (Union[Unset, int]):  Default: 50.
        offset (Union[Unset, int]):  Default: 0.

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Problem, list['Delivery']]
     """


    return (await asyncio_detailed(
        webhook_id=webhook_id,
client=client,
status=status,
limit=limit,
offset=offset,

    )).parsed
