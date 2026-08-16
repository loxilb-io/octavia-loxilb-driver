from http import HTTPStatus
from typing import Any, Dict, List, Optional, Union, cast

import httpx

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.error import Error
from ...models.vlan_member_entry import VlanMemberEntry
from ...types import UNSET, Response


def _get_kwargs(
    vlan_id: int,
    *,
    body: VlanMemberEntry,
) -> Dict[str, Any]:
    headers: Dict[str, Any] = {}

    _kwargs: Dict[str, Any] = {
        "method": "post",
        "url": "/config/vlan/{vlan_id}/member".format(
            vlan_id=vlan_id,
        ),
    }

    _body = body.to_dict()

    _kwargs["json"] = _body
    headers["Content-Type"] = "application/json"

    _kwargs["headers"] = headers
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
    vlan_id: int,
    *,
    client: Union[AuthenticatedClient, Client],
    body: VlanMemberEntry,
) -> Response[Union[Any, Error]]:
    """Add a physical port to a vlan interface

     Add a member to interface Vlan{vlan_id}. If the vlan interface does not exist on LoxiLB it returns a
    '404' error. If such a member is already present on this Vlan interface the API returns '409' sub-
    code 0. If the vlan_id passed is less than 2 or greater than 4094 the API will respond with error
    '400'. If attr with tagging mode is provided it will be honored in config, if not, the default
    tagging mode will be set to 'untagged'. Vlan members may be tagged or untagged, but, the Vlan member
    port may be untagged in only one Vlan interface, deviations from this will cause the API to return
    '409' sub-code 0.

    Args:
        vlan_id (int):
        body (VlanMemberEntry):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Any, Error]]
    """

    kwargs = _get_kwargs(
        vlan_id=vlan_id,
        body=body,
    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)


def sync(
    vlan_id: int,
    *,
    client: Union[AuthenticatedClient, Client],
    body: VlanMemberEntry,
) -> Optional[Union[Any, Error]]:
    """Add a physical port to a vlan interface

     Add a member to interface Vlan{vlan_id}. If the vlan interface does not exist on LoxiLB it returns a
    '404' error. If such a member is already present on this Vlan interface the API returns '409' sub-
    code 0. If the vlan_id passed is less than 2 or greater than 4094 the API will respond with error
    '400'. If attr with tagging mode is provided it will be honored in config, if not, the default
    tagging mode will be set to 'untagged'. Vlan members may be tagged or untagged, but, the Vlan member
    port may be untagged in only one Vlan interface, deviations from this will cause the API to return
    '409' sub-code 0.

    Args:
        vlan_id (int):
        body (VlanMemberEntry):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Any, Error]
    """

    return sync_detailed(
        vlan_id=vlan_id,
        client=client,
        body=body,
    ).parsed


async def asyncio_detailed(
    vlan_id: int,
    *,
    client: Union[AuthenticatedClient, Client],
    body: VlanMemberEntry,
) -> Response[Union[Any, Error]]:
    """Add a physical port to a vlan interface

     Add a member to interface Vlan{vlan_id}. If the vlan interface does not exist on LoxiLB it returns a
    '404' error. If such a member is already present on this Vlan interface the API returns '409' sub-
    code 0. If the vlan_id passed is less than 2 or greater than 4094 the API will respond with error
    '400'. If attr with tagging mode is provided it will be honored in config, if not, the default
    tagging mode will be set to 'untagged'. Vlan members may be tagged or untagged, but, the Vlan member
    port may be untagged in only one Vlan interface, deviations from this will cause the API to return
    '409' sub-code 0.

    Args:
        vlan_id (int):
        body (VlanMemberEntry):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Any, Error]]
    """

    kwargs = _get_kwargs(
        vlan_id=vlan_id,
        body=body,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    vlan_id: int,
    *,
    client: Union[AuthenticatedClient, Client],
    body: VlanMemberEntry,
) -> Optional[Union[Any, Error]]:
    """Add a physical port to a vlan interface

     Add a member to interface Vlan{vlan_id}. If the vlan interface does not exist on LoxiLB it returns a
    '404' error. If such a member is already present on this Vlan interface the API returns '409' sub-
    code 0. If the vlan_id passed is less than 2 or greater than 4094 the API will respond with error
    '400'. If attr with tagging mode is provided it will be honored in config, if not, the default
    tagging mode will be set to 'untagged'. Vlan members may be tagged or untagged, but, the Vlan member
    port may be untagged in only one Vlan interface, deviations from this will cause the API to return
    '409' sub-code 0.

    Args:
        vlan_id (int):
        body (VlanMemberEntry):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Any, Error]
    """

    return (
        await asyncio_detailed(
            vlan_id=vlan_id,
            client=client,
            body=body,
        )
    ).parsed
