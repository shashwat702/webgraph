"""Build Neo4j driver options with hostname and certificate checks enabled."""

import ssl
from urllib.parse import urlsplit

import certifi


def connection_options(uri: str):
    parsed = urlsplit(uri)
    if parsed.scheme not in {"neo4j+s", "bolt+s"}:
        return uri, {}

    # The driver requires an explicit SSL context to use the bundled CAs alongside system trust.
    context = ssl.create_default_context()
    context.load_verify_locations(cafile=certifi.where())
    return parsed._replace(scheme=parsed.scheme.removesuffix("+s")).geturl(), {"ssl_context": context}
