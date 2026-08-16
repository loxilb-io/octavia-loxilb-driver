from http import HTTPStatus
from typing import Any, Dict, List, Optional, Union, cast

import httpx

from ... import errors
from ...client import AuthenticatedClient, Client
from ...models.error import Error
from ...models.logs import Logs
from ...types import UNSET, Response, Unset


def _get_kwargs(
    *,
    lines: Union[Unset, str] = UNSET,
    level: Union[Unset, str] = UNSET,
    keyword: Union[Unset, str] = UNSET,
) -> Dict[str, Any]:
    params: Dict[str, Any] = {}

    params["lines"] = lines

    params["level"] = level

    params["keyword"] = keyword

    params = {k: v for k, v in params.items() if v is not UNSET and v is not None}

    _kwargs: Dict[str, Any] = {
        "method": "get",
        "url": "/logs",
        "params": params,
    }

    return _kwargs


def _parse_response(
    *, client: Union[AuthenticatedClient, Client], response: httpx.Response
) -> Optional[Union[Error, Logs]]:
    if response.status_code == HTTPStatus.OK:
        response_200 = Logs.from_dict(response.json())

        return response_200
    if response.status_code == HTTPStatus.BAD_REQUEST:
        response_400 = Error.from_dict(response.json())

        return response_400
    if response.status_code == HTTPStatus.INTERNAL_SERVER_ERROR:
        response_500 = Error.from_dict(response.json())

        return response_500
    if client.raise_on_unexpected_status:
        raise errors.UnexpectedStatus(response.status_code, response.content)
    else:
        return None


def _build_response(
    *, client: Union[AuthenticatedClient, Client], response: httpx.Response
) -> Response[Union[Error, Logs]]:
    return Response(
        status_code=HTTPStatus(response.status_code),
        content=response.content,
        headers=response.headers,
        parsed=_parse_response(client=client, response=response),
    )


def sync_detailed(
    *,
    client: Union[AuthenticatedClient, Client],
    lines: Union[Unset, str] = UNSET,
    level: Union[Unset, str] = UNSET,
    keyword: Union[Unset, str] = UNSET,
) -> Response[Union[Error, Logs]]:
    """Fetch logs with optional filtering

     Fetch the latest logs from the system with optional filtering by number of lines, log level, or
    keyword.

    Args:
        lines (Union[Unset, str]):
        level (Union[Unset, str]):
        keyword (Union[Unset, str]):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Error, Logs]]
    """

    kwargs = _get_kwargs(
        lines=lines,
        level=level,
        keyword=keyword,
    )

    response = client.get_httpx_client().request(
        **kwargs,
    )

    return _build_response(client=client, response=response)


def sync(
    *,
    client: Union[AuthenticatedClient, Client],
    lines: Union[Unset, str] = UNSET,
    level: Union[Unset, str] = UNSET,
    keyword: Union[Unset, str] = UNSET,
) -> Optional[Union[Error, Logs]]:
    """Fetch logs with optional filtering

     Fetch the latest logs from the system with optional filtering by number of lines, log level, or
    keyword.

    Args:
        lines (Union[Unset, str]):
        level (Union[Unset, str]):
        keyword (Union[Unset, str]):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Error, Logs]
    """

    return sync_detailed(
        client=client,
        lines=lines,
        level=level,
        keyword=keyword,
    ).parsed


async def asyncio_detailed(
    *,
    client: Union[AuthenticatedClient, Client],
    lines: Union[Unset, str] = UNSET,
    level: Union[Unset, str] = UNSET,
    keyword: Union[Unset, str] = UNSET,
) -> Response[Union[Error, Logs]]:
    """Fetch logs with optional filtering

     Fetch the latest logs from the system with optional filtering by number of lines, log level, or
    keyword.

    Args:
        lines (Union[Unset, str]):
        level (Union[Unset, str]):
        keyword (Union[Unset, str]):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Response[Union[Error, Logs]]
    """

    kwargs = _get_kwargs(
        lines=lines,
        level=level,
        keyword=keyword,
    )

    response = await client.get_async_httpx_client().request(**kwargs)

    return _build_response(client=client, response=response)


async def asyncio(
    *,
    client: Union[AuthenticatedClient, Client],
    lines: Union[Unset, str] = UNSET,
    level: Union[Unset, str] = UNSET,
    keyword: Union[Unset, str] = UNSET,
) -> Optional[Union[Error, Logs]]:
    """Fetch logs with optional filtering

     Fetch the latest logs from the system with optional filtering by number of lines, log level, or
    keyword.

    Args:
        lines (Union[Unset, str]):
        level (Union[Unset, str]):
        keyword (Union[Unset, str]):

    Raises:
        errors.UnexpectedStatus: If the server returns an undocumented status code and Client.raise_on_unexpected_status is True.
        httpx.TimeoutException: If the request takes longer than Client.timeout.

    Returns:
        Union[Error, Logs]
    """

    return (
        await asyncio_detailed(
            client=client,
            lines=lines,
            level=level,
            keyword=keyword,
        )
    ).parsed
