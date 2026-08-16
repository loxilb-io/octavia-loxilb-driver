from http import HTTPStatus
from typing import Any, Dict, List, Optional, Union, cast

import httpx

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.error import Error
from ...models.vxlan_entry import VxlanEntry
from ...types import UNSET, Response


def _get_kwargs(
    vxlan_id: int,
    peer_ip: str,
) -> Dict[str, Any]:
    _kwargs: Dict[str, Any] = {
        "method": "delete",
        "url": "/config/tunnel/vxlan/{vxlan_id}/peer/{peer_ip}".format(
            vxlan_id=vxlan_id,
            peer_ip=peer_ip,
        ),
    }

    return _kwargs


def _parse_response(
    *, client: Union[AuthenticatedClient, Client], response: httpx.Response
) -> Optional[Union[Error, VxlanEntry]]:
    if response.status_code == HTTPStatus.OK:
        response_200 = VxlanEntry.from_dict(response.json())

        return response_200
    if response.status_code == HTTPStatus.UNAUTHORIZED:
        response_401 = Error.from_dict(response.json())

        return response_401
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
) -> Response[Union[Error, VxlanEntry]]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    vxlan_id: int,
    peer_ip: str,
    *,
    client: Union[AuthenticatedClient, Client],
) -> Response[Union[Error, VxlanEntry]]:
    """Remove a one of vxlan remote(peer) ip address configuration

     Return a list of existing tunnels of a type. If there're no tunnels to return, empty list will be
    returned.

    Args:
        vxlan_id (int):
        peer_ip (str):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Error, VxlanEntry]]
    """

    kwargs = _get_kwargs(
        vxlan_id=vxlan_id,
        peer_ip=peer_ip,
    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)


def sync(
    vxlan_id: int,
    peer_ip: str,
    *,
    client: Union[AuthenticatedClient, Client],
) -> Optional[Union[Error, VxlanEntry]]:
    """Remove a one of vxlan remote(peer) ip address configuration

     Return a list of existing tunnels of a type. If there're no tunnels to return, empty list will be
    returned.

    Args:
        vxlan_id (int):
        peer_ip (str):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Error, VxlanEntry]
    """

    return sync_detailed(
        vxlan_id=vxlan_id,
        peer_ip=peer_ip,
        client=client,
    ).parsed


async def asyncio_detailed(
    vxlan_id: int,
    peer_ip: str,
    *,
    client: Union[AuthenticatedClient, Client],
) -> Response[Union[Error, VxlanEntry]]:
    """Remove a one of vxlan remote(peer) ip address configuration

     Return a list of existing tunnels of a type. If there're no tunnels to return, empty list will be
    returned.

    Args:
        vxlan_id (int):
        peer_ip (str):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Error, VxlanEntry]]
    """

    kwargs = _get_kwargs(
        vxlan_id=vxlan_id,
        peer_ip=peer_ip,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    vxlan_id: int,
    peer_ip: str,
    *,
    client: Union[AuthenticatedClient, Client],
) -> Optional[Union[Error, VxlanEntry]]:
    """Remove a one of vxlan remote(peer) ip address configuration

     Return a list of existing tunnels of a type. If there're no tunnels to return, empty list will be
    returned.

    Args:
        vxlan_id (int):
        peer_ip (str):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Error, VxlanEntry]
    """

    return (
        await asyncio_detailed(
            vxlan_id=vxlan_id,
            peer_ip=peer_ip,
            client=client,
        )
    ).parsed
