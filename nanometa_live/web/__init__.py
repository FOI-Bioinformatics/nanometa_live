"""The built web interface that ships inside the package.

Imports nothing outside the standard library: the Dash app imports this
module to decide whether to offer a link, and it must start with fastapi,
uvicorn, a2wsgi and pydantic absent.
"""

from pathlib import Path
from typing import Optional

BUILD_COMMAND = ("npm --prefix frontend ci --ignore-scripts && "
                 "npm --prefix frontend run build")


def dist_dir() -> Path:
    """Where the build lands: ``<package>/web/dist``."""
    return Path(__file__).resolve().parent / "dist"


def frontend_built(dist: Optional[Path] = None) -> bool:
    """True when the build is present (its index.html exists)."""
    return (Path(dist) if dist is not None else dist_dir()).joinpath(
        "index.html").is_file()
