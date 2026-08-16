from http import HTTPStatus
from typing import Any, Dict, List, Optional, Union, cast

import httpx

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.bgp_policy_defined_sets_mod import BGPPolicyDefinedSetsMod
from ...models.error import Error
from ...types import UNSET, Response


def _get_kwargs(
    defineset_type: str,
    *,
    body: BGPPolicyDefinedSetsMod,
) -> Dict[str, Any]:
    headers: Dict[str, Any] = {}

    _kwargs: Dict[str, Any] = {
        "method": "post",
        "url": "/config/bgp/policy/definedsets/{defineset_type}".format(
            defineset_type=defineset_type,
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
    defineset_type: str,
    *,
    client: Union[AuthenticatedClient, Client],
    body: BGPPolicyDefinedSetsMod,
) -> Response[Union[Any, Error]]:
    """Adds a BGP  definedsets for making Policy

     Adds a BGP definedsets for making Policy

    Args:
        defineset_type (str):
        body (BGPPolicyDefinedSetsMod):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Any, Error]]
    """

    kwargs = _get_kwargs(
        defineset_type=defineset_type,
        body=body,
    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)


def sync(
    defineset_type: str,
    *,
    client: Union[AuthenticatedClient, Client],
    body: BGPPolicyDefinedSetsMod,
) -> Optional[Union[Any, Error]]:
    """Adds a BGP  definedsets for making Policy

     Adds a BGP definedsets for making Policy

    Args:
        defineset_type (str):
        body (BGPPolicyDefinedSetsMod):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Any, Error]
    """

    return sync_detailed(
        defineset_type=defineset_type,
        client=client,
        body=body,
    ).parsed


async def asyncio_detailed(
    defineset_type: str,
    *,
    client: Union[AuthenticatedClient, Client],
    body: BGPPolicyDefinedSetsMod,
) -> Response[Union[Any, Error]]:
    """Adds a BGP  definedsets for making Policy

     Adds a BGP definedsets for making Policy

    Args:
        defineset_type (str):
        body (BGPPolicyDefinedSetsMod):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Any, Error]]
    """

    kwargs = _get_kwargs(
        defineset_type=defineset_type,
        body=body,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    defineset_type: str,
    *,
    client: Union[AuthenticatedClient, Client],
    body: BGPPolicyDefinedSetsMod,
) -> Optional[Union[Any, Error]]:
    """Adds a BGP  definedsets for making Policy

     Adds a BGP definedsets for making Policy

    Args:
        defineset_type (str):
        body (BGPPolicyDefinedSetsMod):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Any, Error]
    """

    return (
        await asyncio_detailed(
            defineset_type=defineset_type,
            client=client,
            body=body,
        )
    ).parsed
