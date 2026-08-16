from http import HTTPStatus
from typing import Any, Dict, List, Optional, Union, cast

import httpx

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.error import Error
from ...types import UNSET, Response, Unset


def _get_kwargs(
    hosturl: str,
    ip_address: str,
    port: float,
    portmax: float,
    proto: str,
    *,
    bgp: Union[Unset, bool] = UNSET,
    block: Union[Unset, float] = UNSET,
) -> Dict[str, Any]:
    params: Dict[str, Any] = {}

    params["bgp"] = bgp

    params["block"] = block

    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}

    _kwargs: Dict[str, Any] = {
        "method": "delete",
        "url": "/config/loadbalancer/hosturl/{hosturl}/externalipaddress/{ip_address}/port/{port}/portmax/{portmax}/protocol/{proto}".format(
            hosturl=hosturl,
            ip_address=ip_address,
            port=port,
            portmax=portmax,
            proto=proto,
        ),
        "params": params,
    }

    return _kwargs


def _parse_response(
    *, client: Union[AuthenticatedClient, Client], response: httpx.Response
) -> Optional[Union[Any, Error]]:
    if response.status_code == HTTPStatus.NO_CONTENT:
        response_204 = cast(Any, None)
        return response_204
    if response.status_code == HTTPStatus.BAD_REQUEST:
        response_400 = Error.from_dict(response.json())

        return response_400
    if response.status_code == HTTPStatus.UNAUTHORIZED:
        response_401 = Error.from_dict(response.json())

        return response_401
    if response.status_code == HTTPStatus.FORBIDDEN:
        response_403 = Error.from_dict(response.json())

        return response_403
    if response.status_code == HTTPStatus.NOT_FOUND:
        response_404 = Error.from_dict(response.json())

        return response_404
    if response.status_code == HTTPStatus.CONFLICT:
        response_409 = Error.from_dict(response.json())

        return response_409
    if response.status_code == HTTPStatus.INTERNAL_SERVER_ERROR:
        response_500 = Error.from_dict(response.json())

        return response_500
    if response.status_code == HTTPStatus.SERVICE_UNAVAILABLE:
        response_503 = Error.from_dict(response.json())

        return response_503
    if client.raise_on_unexpected_status:
        raise errors.UnexpectedStatus(response.status_code, response.content)
    else:
        return None


def _build_response(
    *, client: Union[AuthenticatedClient, Client], response: httpx.Response
) -> Response[Union[Any, Error]]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    hosturl: str,
    ip_address: str,
    port: float,
    portmax: float,
    proto: str,
    *,
    client: Union[AuthenticatedClient, Client],
    bgp: Union[Unset, bool] = UNSET,
    block: Union[Unset, float] = UNSET,
) -> Response[Union[Any, Error]]:
    """Delete an existing Load balancer service

     Delete an existing load balancer service with .

    Args:
        hosturl (str):
        ip_address (str):
        port (float):
        portmax (float):
        proto (str):
        bgp (Union[Unset, bool]):
        block (Union[Unset, float]):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Any, Error]]
    """

    kwargs = _get_kwargs(
        hosturl=hosturl,
        ip_address=ip_address,
        port=port,
        portmax=portmax,
        proto=proto,
        bgp=bgp,
        block=block,
    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)


def sync(
    hosturl: str,
    ip_address: str,
    port: float,
    portmax: float,
    proto: str,
    *,
    client: Union[AuthenticatedClient, Client],
    bgp: Union[Unset, bool] = UNSET,
    block: Union[Unset, float] = UNSET,
) -> Optional[Union[Any, Error]]:
    """Delete an existing Load balancer service

     Delete an existing load balancer service with .

    Args:
        hosturl (str):
        ip_address (str):
        port (float):
        portmax (float):
        proto (str):
        bgp (Union[Unset, bool]):
        block (Union[Unset, float]):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Any, Error]
    """

    return sync_detailed(
        hosturl=hosturl,
        ip_address=ip_address,
        port=port,
        portmax=portmax,
        proto=proto,
        client=client,
        bgp=bgp,
        block=block,
    ).parsed


async def asyncio_detailed(
    hosturl: str,
    ip_address: str,
    port: float,
    portmax: float,
    proto: str,
    *,
    client: Union[AuthenticatedClient, Client],
    bgp: Union[Unset, bool] = UNSET,
    block: Union[Unset, float] = UNSET,
) -> Response[Union[Any, Error]]:
    """Delete an existing Load balancer service

     Delete an existing load balancer service with .

    Args:
        hosturl (str):
        ip_address (str):
        port (float):
        portmax (float):
        proto (str):
        bgp (Union[Unset, bool]):
        block (Union[Unset, float]):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Any, Error]]
    """

    kwargs = _get_kwargs(
        hosturl=hosturl,
        ip_address=ip_address,
        port=port,
        portmax=portmax,
        proto=proto,
        bgp=bgp,
        block=block,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    hosturl: str,
    ip_address: str,
    port: float,
    portmax: float,
    proto: str,
    *,
    client: Union[AuthenticatedClient, Client],
    bgp: Union[Unset, bool] = UNSET,
    block: Union[Unset, float] = UNSET,
) -> Optional[Union[Any, Error]]:
    """Delete an existing Load balancer service

     Delete an existing load balancer service with .

    Args:
        hosturl (str):
        ip_address (str):
        port (float):
        portmax (float):
        proto (str):
        bgp (Union[Unset, bool]):
        block (Union[Unset, float]):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Any, Error]
    """

    return (
        await asyncio_detailed(
            hosturl=hosturl,
            ip_address=ip_address,
            port=port,
            portmax=portmax,
            proto=proto,
            client=client,
            bgp=bgp,
            block=block,
        )
    ).parsed
