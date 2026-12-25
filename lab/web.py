"""A small JSON router on the standard library. Other parts add their routes with @router.get(...)."""

import json
import re
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any


class HttpError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


@dataclass
class Request:
    conn: sqlite3.Connection
    method: str
    path: str
    query: dict[str, str] = field(default_factory=dict)
    params: dict[str, str] = field(default_factory=dict)  # the :names in the route
    body: dict[str, Any] = field(default_factory=dict)
    headers: dict[str, str] = field(default_factory=dict)


@dataclass
class Raw:
    """Bytes with a media type, for blobs and files. Any other return value is sent as JSON."""

    media: str
    body: bytes
    status: int = 200


Handler = Callable[[Request], Any]


class Router:
    def __init__(self) -> None:
        self.routes: list[tuple[str, re.Pattern[str], Handler]] = []

    def add(self, method: str, pattern: str) -> Callable[[Handler], Handler]:
        regex = re.compile("^" + re.sub(r":(\w+)", r"(?P<\1>[^/]+)", pattern) + "$")

        def register(handler: Handler) -> Handler:
            self.routes.append((method, regex, handler))
            return handler

        return register

    def get(self, pattern: str) -> Callable[[Handler], Handler]:
        return self.add("GET", pattern)

    def post(self, pattern: str) -> Callable[[Handler], Handler]:
        return self.add("POST", pattern)

    def put(self, pattern: str) -> Callable[[Handler], Handler]:
        return self.add("PUT", pattern)

    def include(self, other: "Router") -> None:
        self.routes.extend(other.routes)

    def call(self, request: Request) -> Raw:
        for method, regex, handler in self.routes:
            match = regex.match(request.path)
            if match and method == request.method:
                request.params = match.groupdict()
                try:
                    result = handler(request)
                except HttpError as error:
                    return as_json({"error": str(error)}, error.status)
                except KeyError as error:
                    return as_json({"error": str(error.args[0] if error.args else error)}, 404)
                except ValueError as error:
                    return as_json({"error": str(error)}, 400)
                return result if isinstance(result, Raw) else as_json(result)
        return as_json({"error": f"no route {request.method} {request.path}"}, 404)


def as_json(value: Any, status: int = 200) -> Raw:
    return Raw("application/json", json.dumps(value, ensure_ascii=False).encode(), status)
