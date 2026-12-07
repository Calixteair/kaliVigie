"""Client de l'API REST de Miniflux 2.3 (https://miniflux.app/docs/api.html)."""

from __future__ import annotations

from types import TracebackType
from typing import Any, Self

import httpx

# `POST /v1/feeds` avec `crawler` télécharge et analyse le flux avant de répondre : jusqu'à 20 s
# observées en réel, d'où un délai dédié bien plus large que celui des autres appels.
CREATE_TIMEOUT = 120.0


class MinifluxError(RuntimeError):
    """Échec d'un appel à Miniflux ; le message ne contient ni clé ni mot de passe."""

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


class MinifluxClient:
    """Authentification par clé d'API (`X-Auth-Token`), sinon identifiant et mot de passe (dev)."""

    def __init__(
        self,
        base_url: str,
        api_key: str | None = None,
        username: str | None = None,
        password: str | None = None,
        timeout: float = 20,
        create_timeout: float = CREATE_TIMEOUT,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        headers: dict[str, str] = {}
        auth: httpx.BasicAuth | None = None
        if api_key:
            headers["X-Auth-Token"] = api_key
        elif username and password:
            auth = httpx.BasicAuth(username, password)
        else:
            raise MinifluxError("Miniflux : ni clé d'API ni identifiant et mot de passe")
        self._create_timeout = httpx.Timeout(create_timeout, connect=min(timeout, 10))
        self._http = httpx.Client(
            base_url=base_url.rstrip("/"),
            headers=headers,
            auth=auth,
            timeout=httpx.Timeout(timeout, connect=min(timeout, 10)),
            transport=transport,
        )

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()

    def _request(
        self,
        method: str,
        path: str,
        *,
        json: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
        timeout: httpx.Timeout | None = None,
    ) -> Any:
        options: dict[str, Any] = {} if timeout is None else {"timeout": timeout}
        try:
            response = self._http.request(method, path, json=json, params=params, **options)
        except httpx.HTTPError as exc:
            raise MinifluxError(f"Miniflux {method} {path} : {type(exc).__name__}") from exc
        if response.is_error:
            raise MinifluxError(
                f"Miniflux {method} {path} : HTTP {response.status_code} {_message(response)}",
                response.status_code,
            )
        try:
            return response.json()
        except ValueError as exc:
            raise MinifluxError(f"Miniflux {method} {path} : réponse non JSON") from exc

    def categories(self) -> list[dict[str, Any]]:
        return self._request("GET", "/v1/categories")

    def create_category(self, title: str) -> dict[str, Any]:
        return self._request("POST", "/v1/categories", json={"title": title})

    def feeds(self) -> list[dict[str, Any]]:
        return self._request("GET", "/v1/feeds")

    def create_feed(self, url: str, category_id: int, crawler: bool = True) -> int:
        body = {"feed_url": url, "category_id": category_id, "crawler": crawler}
        reponse = self._request("POST", "/v1/feeds", json=body, timeout=self._create_timeout)
        return int(reponse["feed_id"])

    def update_feed(self, feed_id: int, **champs: Any) -> dict[str, Any]:
        return self._request("PUT", f"/v1/feeds/{int(feed_id)}", json=champs)

    def entries(self, after_entry_id: int, limit: int = 100) -> list[dict[str, Any]]:
        """Entrées d'identifiant > `after_entry_id`, par id croissant, tous statuts confondus."""
        params = {
            "after_entry_id": after_entry_id,
            "order": "id",
            "direction": "asc",
            "limit": limit,
        }
        return self._request("GET", "/v1/entries", params=params)["entries"]


def _message(response: httpx.Response) -> str:
    """Message d'erreur renvoyé par Miniflux (`error_message`), tronqué."""
    try:
        body = response.json()
        text = body.get("error_message", "") if isinstance(body, dict) else ""
    except ValueError:
        text = ""
    return str(text)[:200]
