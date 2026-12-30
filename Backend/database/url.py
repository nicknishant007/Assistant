from sqlalchemy.engine import URL, make_url


_POSTGRESQL_DRIVERS = {
    "postgres",
    "postgresql",
    "postgresql+psycopg",
    "postgresql+psycopg2",
    "postgresql+asyncpg",
}
_SSL_MODES = {
    "disable",
    "allow",
    "prefer",
    "require",
    "verify-ca",
    "verify-full",
}
_UNSUPPORTED_SSL_URL_OPTIONS = {
    "sslcert",
    "sslkey",
    "sslrootcert",
    "sslcrl",
    "sslpassword",
}


def async_database_config(database_url: str | URL) -> tuple[URL, dict[str, object]]:
    url = make_url(database_url) if isinstance(database_url, str) else database_url
    if url.drivername not in _POSTGRESQL_DRIVERS:
        raise ValueError("Async database sessions require a PostgreSQL URL")

    query = dict(url.query)
    query.pop("channel_binding",None)
    unsupported_options = _UNSUPPORTED_SSL_URL_OPTIONS.intersection(query)
    if unsupported_options:
        option_names = ", ".join(sorted(unsupported_options))
        raise ValueError(
            "Async database URL uses unsupported SSL file options: "
            f"{option_names}"
        )

    sslmode = query.pop("sslmode", None)
    ssl_option = query.pop("ssl", None)
    if sslmode is not None and ssl_option is not None:
        raise ValueError("Use only one of sslmode or ssl in DATABASE_URL")

    connect_args: dict[str, object] = {}
    requested_ssl = sslmode if sslmode is not None else ssl_option
    if requested_ssl is not None:
        if not isinstance(requested_ssl, str):
            raise ValueError("DATABASE_URL SSL mode must be a single value")

        normalized_ssl = requested_ssl.lower()
        if normalized_ssl in {"true", "false"} and ssl_option is not None:
            connect_args["ssl"] = normalized_ssl == "true"
        elif normalized_ssl in _SSL_MODES:
            connect_args["ssl"] = normalized_ssl
        else:
            raise ValueError("DATABASE_URL contains an invalid SSL mode")

    return (
        url.set(
            drivername="postgresql+asyncpg",
            query=query,
        ),
        connect_args,
    )
