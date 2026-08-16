from http import HTTPStatus
from typing import Any, Dict, List, Optional, Union, cast

import httpx

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.error import Error
from ...types import UNSET, Response, Unset


def _get_kwargs(
    *,
    source_ip: Union[Unset, str] = UNSET,
    destination_ip: Union[Unset, str] = UNSET,
    min_source_port: Union[Unset, int] = UNSET,
    max_source_port: Union[Unset, int] = UNSET,
    min_destination_port: Union[Unset, int] = UNSET,
    max_destination_port: Union[Unset, int] = UNSET,
    protocol: Union[Unset, int] = UNSET,
    port_name: Union[Unset, str] = UNSET,
    preference: Union[Unset, int] = UNSET,
) -> Dict[str, Any]:
    params: Dict[str, Any] = {}

    params["sourceIP"] = source_ip

    params["destinationIP"] = destination_ip

    params["minSourcePort"] = min_source_port

    params["maxSourcePort"] = max_source_port

    params["minDestinationPort"] = min_destination_port

    params["maxDestinationPort"] = max_destination_port

    params["protocol"] = protocol

    params["portName"] = port_name

    params["preference"] = preference

    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}

    _kwargs: Dict[str, Any] = {
        "method": "delete",
        "url": "/config/firewall",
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
    *,
    client: Union[AuthenticatedClient, Client],
    source_ip: Union[Unset, str] = UNSET,
    destination_ip: Union[Unset, str] = UNSET,
    min_source_port: Union[Unset, int] = UNSET,
    max_source_port: Union[Unset, int] = UNSET,
    min_destination_port: Union[Unset, int] = UNSET,
    max_destination_port: Union[Unset, int] = UNSET,
    protocol: Union[Unset, int] = UNSET,
    port_name: Union[Unset, str] = UNSET,
    preference: Union[Unset, int] = UNSET,
) -> Response[Union[Any, Error]]:
    """Delete of the firewall service

     Delete of the firewall service.

    Args:
        source_ip (Union[Unset, str]):
        destination_ip (Union[Unset, str]):
        min_source_port (Union[Unset, int]):
        max_source_port (Union[Unset, int]):
        min_destination_port (Union[Unset, int]):
        max_destination_port (Union[Unset, int]):
        protocol (Union[Unset, int]):
        port_name (Union[Unset, str]):
        preference (Union[Unset, int]):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Any, Error]]
    """

    kwargs = _get_kwargs(
        source_ip=source_ip,
        destination_ip=destination_ip,
        min_source_port=min_source_port,
        max_source_port=max_source_port,
        min_destination_port=min_destination_port,
        max_destination_port=max_destination_port,
        protocol=protocol,
        port_name=port_name,
        preference=preference,
    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)


def sync(
    *,
    client: Union[AuthenticatedClient, Client],
    source_ip: Union[Unset, str] = UNSET,
    destination_ip: Union[Unset, str] = UNSET,
    min_source_port: Union[Unset, int] = UNSET,
    max_source_port: Union[Unset, int] = UNSET,
    min_destination_port: Union[Unset, int] = UNSET,
    max_destination_port: Union[Unset, int] = UNSET,
    protocol: Union[Unset, int] = UNSET,
    port_name: Union[Unset, str] = UNSET,
    preference: Union[Unset, int] = UNSET,
) -> Optional[Union[Any, Error]]:
    """Delete of the firewall service

     Delete of the firewall service.

    Args:
        source_ip (Union[Unset, str]):
        destination_ip (Union[Unset, str]):
        min_source_port (Union[Unset, int]):
        max_source_port (Union[Unset, int]):
        min_destination_port (Union[Unset, int]):
        max_destination_port (Union[Unset, int]):
        protocol (Union[Unset, int]):
        port_name (Union[Unset, str]):
        preference (Union[Unset, int]):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Any, Error]
    """

    return sync_detailed(
        client=client,
        source_ip=source_ip,
        destination_ip=destination_ip,
        min_source_port=min_source_port,
        max_source_port=max_source_port,
        min_destination_port=min_destination_port,
        max_destination_port=max_destination_port,
        protocol=protocol,
        port_name=port_name,
        preference=preference,
    ).parsed


async def asyncio_detailed(
    *,
    client: Union[AuthenticatedClient, Client],
    source_ip: Union[Unset, str] = UNSET,
    destination_ip: Union[Unset, str] = UNSET,
    min_source_port: Union[Unset, int] = UNSET,
    max_source_port: Union[Unset, int] = UNSET,
    min_destination_port: Union[Unset, int] = UNSET,
    max_destination_port: Union[Unset, int] = UNSET,
    protocol: Union[Unset, int] = UNSET,
    port_name: Union[Unset, str] = UNSET,
    preference: Union[Unset, int] = UNSET,
) -> Response[Union[Any, Error]]:
    """Delete of the firewall service

     Delete of the firewall service.

    Args:
        source_ip (Union[Unset, str]):
        destination_ip (Union[Unset, str]):
        min_source_port (Union[Unset, int]):
        max_source_port (Union[Unset, int]):
        min_destination_port (Union[Unset, int]):
        max_destination_port (Union[Unset, int]):
        protocol (Union[Unset, int]):
        port_name (Union[Unset, str]):
        preference (Union[Unset, int]):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Any, Error]]
    """

    kwargs = _get_kwargs(
        source_ip=source_ip,
        destination_ip=destination_ip,
        min_source_port=min_source_port,
        max_source_port=max_source_port,
        min_destination_port=min_destination_port,
        max_destination_port=max_destination_port,
        protocol=protocol,
        port_name=port_name,
        preference=preference,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    *,
    client: Union[AuthenticatedClient, Client],
    source_ip: Union[Unset, str] = UNSET,
    destination_ip: Union[Unset, str] = UNSET,
    min_source_port: Union[Unset, int] = UNSET,
    max_source_port: Union[Unset, int] = UNSET,
    min_destination_port: Union[Unset, int] = UNSET,
    max_destination_port: Union[Unset, int] = UNSET,
    protocol: Union[Unset, int] = UNSET,
    port_name: Union[Unset, str] = UNSET,
    preference: Union[Unset, int] = UNSET,
) -> Optional[Union[Any, Error]]:
    """Delete of the firewall service

     Delete of the firewall service.

    Args:
        source_ip (Union[Unset, str]):
        destination_ip (Union[Unset, str]):
        min_source_port (Union[Unset, int]):
        max_source_port (Union[Unset, int]):
        min_destination_port (Union[Unset, int]):
        max_destination_port (Union[Unset, int]):
        protocol (Union[Unset, int]):
        port_name (Union[Unset, str]):
        preference (Union[Unset, int]):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Any, Error]
    """

    return (
        await asyncio_detailed(
            client=client,
            source_ip=source_ip,
            destination_ip=destination_ip,
            min_source_port=min_source_port,
            max_source_port=max_source_port,
            min_destination_port=min_destination_port,
            max_destination_port=max_destination_port,
            protocol=protocol,
            port_name=port_name,
            preference=preference,
        )
    ).parsed
