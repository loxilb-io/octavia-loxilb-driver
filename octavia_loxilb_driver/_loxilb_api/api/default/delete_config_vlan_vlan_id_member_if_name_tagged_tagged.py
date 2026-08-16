from http import HTTPStatus
from typing import Any, Dict, List, Optional, Union, cast

import httpx

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.error import Error
from ...types import UNSET, Response


def _get_kwargs(
    vlan_id: int,
    if_name: str,
    tagged: bool,
) -> Dict[str, Any]:
    _kwargs: Dict[str, Any] = {
        "method": "delete",
        "url": "/config/vlan/{vlan_id}/member/{if_name}/tagged/{tagged}".format(
            vlan_id=vlan_id,
            if_name=if_name,
            tagged=tagged,
        ),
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
    if response.status_code == HTTPStatus.NOT_FOUND:
        response_404 = Error.from_dict(response.json())

        return response_404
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
    vlan_id: int,
    if_name: str,
    tagged: bool,
    *,
    client: Union[AuthenticatedClient, Client],
) -> Response[Union[Any, Error]]:
    """Remove a vlan member from a vlan interface

     Remove a vlan member from a vlan interface which is defined by vlan_id. If the Vlan interface does
    not exist on LoxiLB OR a vlan member 'if_name' is not present on the interface the API will return
    '404'. If the vlan_id passed is less than 2 or greater than 4094 the API will respond with error
    '400'.

    Args:
        vlan_id (int):
        if_name (str):
        tagged (bool):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Any, Error]]
    """

    kwargs = _get_kwargs(
        vlan_id=vlan_id,
        if_name=if_name,
        tagged=tagged,
    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)


def sync(
    vlan_id: int,
    if_name: str,
    tagged: bool,
    *,
    client: Union[AuthenticatedClient, Client],
) -> Optional[Union[Any, Error]]:
    """Remove a vlan member from a vlan interface

     Remove a vlan member from a vlan interface which is defined by vlan_id. If the Vlan interface does
    not exist on LoxiLB OR a vlan member 'if_name' is not present on the interface the API will return
    '404'. If the vlan_id passed is less than 2 or greater than 4094 the API will respond with error
    '400'.

    Args:
        vlan_id (int):
        if_name (str):
        tagged (bool):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Any, Error]
    """

    return sync_detailed(
        vlan_id=vlan_id,
        if_name=if_name,
        tagged=tagged,
        client=client,
    ).parsed


async def asyncio_detailed(
    vlan_id: int,
    if_name: str,
    tagged: bool,
    *,
    client: Union[AuthenticatedClient, Client],
) -> Response[Union[Any, Error]]:
    """Remove a vlan member from a vlan interface

     Remove a vlan member from a vlan interface which is defined by vlan_id. If the Vlan interface does
    not exist on LoxiLB OR a vlan member 'if_name' is not present on the interface the API will return
    '404'. If the vlan_id passed is less than 2 or greater than 4094 the API will respond with error
    '400'.

    Args:
        vlan_id (int):
        if_name (str):
        tagged (bool):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Any, Error]]
    """

    kwargs = _get_kwargs(
        vlan_id=vlan_id,
        if_name=if_name,
        tagged=tagged,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    vlan_id: int,
    if_name: str,
    tagged: bool,
    *,
    client: Union[AuthenticatedClient, Client],
) -> Optional[Union[Any, Error]]:
    """Remove a vlan member from a vlan interface

     Remove a vlan member from a vlan interface which is defined by vlan_id. If the Vlan interface does
    not exist on LoxiLB OR a vlan member 'if_name' is not present on the interface the API will return
    '404'. If the vlan_id passed is less than 2 or greater than 4094 the API will respond with error
    '400'.

    Args:
        vlan_id (int):
        if_name (str):
        tagged (bool):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Any, Error]
    """

    return (
        await asyncio_detailed(
            vlan_id=vlan_id,
            if_name=if_name,
            tagged=tagged,
            client=client,
        )
    ).parsed
