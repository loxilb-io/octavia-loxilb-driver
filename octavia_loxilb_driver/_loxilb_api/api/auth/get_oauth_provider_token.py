from http import HTTPStatus
from typing import Any, Dict, List, Optional, Union, cast

import httpx

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.oauth_error_response import OauthErrorResponse
from ...models.oauth_token_response import OauthTokenResponse
from ...types import UNSET, Response


def _get_kwargs(
    provider: str,
    *,
    token: str,
    refreshtoken: str,
) -> Dict[str, Any]:
    params: Dict[str, Any] = {}

    params["token"] = token

    params["refreshtoken"] = refreshtoken

    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}

    _kwargs: Dict[str, Any] = {
        "method": "get",
        "url": "/oauth/{provider}/token".format(
            provider=provider,
        ),
        "params": params,
    }

    return _kwargs


def _parse_response(
    *, client: Union[AuthenticatedClient, Client], response: httpx.Response
) -> Optional[Union[OauthErrorResponse, OauthTokenResponse]]:
    if response.status_code == HTTPStatus.OK:
        response_200 = OauthTokenResponse.from_dict(response.json())

        return response_200
    if response.status_code == HTTPStatus.BAD_REQUEST:
        response_400 = OauthErrorResponse.from_dict(response.json())

        return response_400
    if response.status_code == HTTPStatus.INTERNAL_SERVER_ERROR:
        response_500 = OauthErrorResponse.from_dict(response.json())

        return response_500
    if client.raise_on_unexpected_status:
        raise errors.UnexpectedStatus(response.status_code, response.content)
    else:
        return None


def _build_response(
    *, client: Union[AuthenticatedClient, Client], response: httpx.Response
) -> Response[Union[OauthErrorResponse, OauthTokenResponse]]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    provider: str,
    *,
    client: Union[AuthenticatedClient, Client],
    token: str,
    refreshtoken: str,
) -> Response[Union[OauthErrorResponse, OauthTokenResponse]]:
    """OAuth callback

     Handles the OAuth token refresh workflow for the specified provider.

    Args:
        provider (str):
        token (str):
        refreshtoken (str):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[OauthErrorResponse, OauthTokenResponse]]
    """

    kwargs = _get_kwargs(
        provider=provider,
        token=token,
        refreshtoken=refreshtoken,
    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)


def sync(
    provider: str,
    *,
    client: Union[AuthenticatedClient, Client],
    token: str,
    refreshtoken: str,
) -> Optional[Union[OauthErrorResponse, OauthTokenResponse]]:
    """OAuth callback

     Handles the OAuth token refresh workflow for the specified provider.

    Args:
        provider (str):
        token (str):
        refreshtoken (str):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[OauthErrorResponse, OauthTokenResponse]
    """

    return sync_detailed(
        provider=provider,
        client=client,
        token=token,
        refreshtoken=refreshtoken,
    ).parsed


async def asyncio_detailed(
    provider: str,
    *,
    client: Union[AuthenticatedClient, Client],
    token: str,
    refreshtoken: str,
) -> Response[Union[OauthErrorResponse, OauthTokenResponse]]:
    """OAuth callback

     Handles the OAuth token refresh workflow for the specified provider.

    Args:
        provider (str):
        token (str):
        refreshtoken (str):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[OauthErrorResponse, OauthTokenResponse]]
    """

    kwargs = _get_kwargs(
        provider=provider,
        token=token,
        refreshtoken=refreshtoken,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    provider: str,
    *,
    client: Union[AuthenticatedClient, Client],
    token: str,
    refreshtoken: str,
) -> Optional[Union[OauthErrorResponse, OauthTokenResponse]]:
    """OAuth callback

     Handles the OAuth token refresh workflow for the specified provider.

    Args:
        provider (str):
        token (str):
        refreshtoken (str):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[OauthErrorResponse, OauthTokenResponse]
    """

    return (
        await asyncio_detailed(
            provider=provider,
            client=client,
            token=token,
            refreshtoken=refreshtoken,
        )
    ).parsed
