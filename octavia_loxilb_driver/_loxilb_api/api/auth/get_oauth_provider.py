from http import HTTPStatus
from typing import Any, Dict, List, Optional, Union, cast

import httpx

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.oauth_error_response import OauthErrorResponse
from ...models.oauth_message_response import OauthMessageResponse
from ...types import UNSET, Response


def _get_kwargs(
    provider: str,
) -> Dict[str, Any]:
    _kwargs: Dict[str, Any] = {
        "method": "get",
        "url": "/oauth/{provider}".format(
            provider=provider,
        ),
    }

    return _kwargs


def _parse_response(
    *, client: Union[AuthenticatedClient, Client], response: httpx.Response
) -> Optional[Union[OauthErrorResponse, OauthMessageResponse]]:
    if response.status_code == HTTPStatus.FOUND:
        response_302 = OauthMessageResponse.from_dict(response.json())

        return response_302
    if response.status_code == HTTPStatus.BAD_REQUEST:
        response_400 = OauthErrorResponse.from_dict(response.json())

        return response_400
    if client.raise_on_unexpected_status:
        raise errors.UnexpectedStatus(response.status_code, response.content)
    else:
        return None


def _build_response(
    *, client: Union[AuthenticatedClient, Client], response: httpx.Response
) -> Response[Union[OauthErrorResponse, OauthMessageResponse]]:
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
) -> Response[Union[OauthErrorResponse, OauthMessageResponse]]:
    """OAuth login

     Initiates the OAuth login flow for the specified provider.

    Args:
        provider (str):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[OauthErrorResponse, OauthMessageResponse]]
    """

    kwargs = _get_kwargs(
        provider=provider,
    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)


def sync(
    provider: str,
    *,
    client: Union[AuthenticatedClient, Client],
) -> Optional[Union[OauthErrorResponse, OauthMessageResponse]]:
    """OAuth login

     Initiates the OAuth login flow for the specified provider.

    Args:
        provider (str):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[OauthErrorResponse, OauthMessageResponse]
    """

    return sync_detailed(
        provider=provider,
        client=client,
    ).parsed


async def asyncio_detailed(
    provider: str,
    *,
    client: Union[AuthenticatedClient, Client],
) -> Response[Union[OauthErrorResponse, OauthMessageResponse]]:
    """OAuth login

     Initiates the OAuth login flow for the specified provider.

    Args:
        provider (str):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[OauthErrorResponse, OauthMessageResponse]]
    """

    kwargs = _get_kwargs(
        provider=provider,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    provider: str,
    *,
    client: Union[AuthenticatedClient, Client],
) -> Optional[Union[OauthErrorResponse, OauthMessageResponse]]:
    """OAuth login

     Initiates the OAuth login flow for the specified provider.

    Args:
        provider (str):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[OauthErrorResponse, OauthMessageResponse]
    """

    return (
        await asyncio_detailed(
            provider=provider,
            client=client,
        )
    ).parsed
