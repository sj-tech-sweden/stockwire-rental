"""The version of the app, from pyproject.toml. release-please raises it with every release."""

from importlib import metadata


def app_version() -> str:
    try:
        return metadata.version("stockwire-rental-backend")
    except metadata.PackageNotFoundError:
        return "unknown"
