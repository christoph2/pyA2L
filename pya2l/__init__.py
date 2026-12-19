#!/usr/bin/env python

__copyright__ = """
   pySART - Simplified AUTOSAR-Toolkit for Python.

   (C) 2010-2025 by Christoph Schueler <cpu12.gems.googlemail.com>

   All Rights Reserved

   This program is free software; you can redistribute it and/or modify
   it under the terms of the GNU General Public License as published by
   the Free Software Foundation; either version 2 of the License, or
   (at your option) any later version.

   This program is distributed in the hope that it will be useful,
   but WITHOUT ANY WARRANTY; without even the implied warranty of
   MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
   GNU General Public License for more details.

   You should have received a copy of the GNU General Public License along
   with this program; if not, write to the Free Software Foundation, Inc.,
   51 Franklin Street, Fifth Floor, Boston, MA 02110-1301 USA.

   s. FLOSS-EXCEPTION.txt
"""
__author__ = "Christoph Schueler"

__all__ = [
    # Entry-point functions
    "import_a2l",
    "open_existing",
    "open_create",
    "export_a2l",
    "install_rich_tracebacks",
    # Exceptions
    "InvalidA2LDatabase",
    "MathError",
    "RangeError",
    "StructuralError",
    # Deprecated wrapper (kept for backwards compatibility)
    "DB",
]

import functools
import importlib.resources
import importlib.util
import os
import re
import sys
import typing
import warnings
from collections.abc import Sequence
from io import TextIOWrapper
from pathlib import Path


RICH_AVAILABLE = importlib.util.find_spec("rich") is not None

import pya2l.model as model
from pya2l.a2lparser import ProgressCallback
from pya2l.exceptions import MathError, RangeError, StructuralError
from pya2l.imex import (  # noqa: F401
    export_a2l_db,
    export_json_dict,
    open_a2l_database,
    open_json_database,
)
from pya2l.logger import Logger
from pya2l.templates import doTemplateFromText
from pya2l.version import __version__  # noqa: F401


def install_rich_tracebacks(show_locals: bool = True, max_frames: int = 3) -> bool:
    """Install Rich as the process-wide exception hook (opt-in).

    Importing :mod:`pya2l` never touches ``sys.excepthook``. Call this function
    explicitly, or set ``PYA2L_RICH_TRACEBACK=1`` to install it on import.
    Returns ``True`` when Rich is available and the hook was installed.
    """
    try:
        from rich.traceback import install
    except ImportError:
        return False
    install(show_locals=show_locals, max_frames=max_frames)
    return True


if os.environ.get("PYA2L_RICH_TRACEBACK", "").lower() in ("1", "true", "yes", "on"):
    install_rich_tracebacks()


class InvalidA2LDatabase(Exception):
    """"""

    pass


a2l_logger = Logger("A2LDB", "INFO")


@functools.cache
def _get_a2l_template() -> str:
    with (importlib.resources.files("pya2l.cgen.templates") / "a2l.tmpl").open(encoding="utf8") as data:
        return data.read()


_BLANK_BLOCKS = re.compile(r"(\r?\n)[ \t]*(\r?\n){2,}")


def _get_a2lparser_symbols():
    from pya2l.a2lparser import A2LParser, path_components

    return A2LParser, path_components


def _render_a2l(session: model.SessionProxy, encoding: str) -> str:
    """Render the in-memory session as A2L text with minimal blank blocks."""

    namespace = dict(session=session, model=model)
    rendered = doTemplateFromText(_get_a2l_template(), namespace, formatExceptions=False, encoding=encoding)
    # Collapse runs of >=2 empty lines (with optional whitespace) to a single blank line.
    return _BLANK_BLOCKS.sub(r"\1\1", rendered)


def import_a2l(
    file_name: str,
    debug: bool = False,
    in_memory: bool = False,
    remove_existing: bool = False,
    local: bool = False,
    encoding: str = "latin-1",
    loglevel: str = "INFO",
    progress_bar: bool = True,
    force_overwrite: bool = False,
    output_dir: str | Path | None = None,
    progress_callback: ProgressCallback | None = None,
    include_dirs: Sequence[str | os.PathLike[str]] | None = None,
) -> model.SessionProxy:
    """Import `.a2l` file to `.a2ldb` database.


    Parameters
    ----------
    file_name: str
        Name of the A2L to be imported. If you don't specify an extension ``.a2l`` is added.

    debug: bool
        Additional debugging output.

    in_memory: bool
        Create non-persistent in-memory database.

    remove_existing: bool
        ** DANGER ZONE **: Remove existing database.

    local: bool
        If `True` create A2LDB in current working directory else in A2L source directory.

    encoding: str
        File encoding like "latin-1" or "utf-8" or None to auto-detect.

    loglevel: str
        "INFO" | "WARN" | "DEBUG" | "ERROR" | "CRITICAL"

    progress_bar: bool
        Disable progress bar.

    force_overwrite: bool
        Silently overwrite an existing ``.a2ldb`` without raising an error.

    output_dir: str | Path | None
        If provided, the database file will be created in this directory.
        Takes precedence over `local`. The directory must exist.

    include_dirs: sequence of str or os.PathLike, optional
        Additional directories for A2L and A2ML includes. Relative paths
        are resolved against the current working directory. Search order is
        current working directory, the including file's directory, these
        directories in order, and finally ASAP_INCLUDE.

    Returns
    -------
    SQLAlchemy session object.

    Raises
    ------
    OSError
        If database already exists and *force_overwrite* is ``False``, or if `output_dir` does not exist.

    """

    A2LParser, _ = _get_a2lparser_symbols()
    a2l_parser = A2LParser(progress_callback=progress_callback)
    db = a2l_parser.parse(
        file_name=file_name,
        local=local,
        in_memory=in_memory,
        encoding=encoding,
        remove_existing=remove_existing,
        force_overwrite=force_overwrite,
        loglevel=loglevel,
        progress_bar=progress_bar,
        output_dir=output_dir,
        include_dirs=include_dirs,
    )
    session = db.session
    session.commit()
    session.setup_ifdata_parser(loglevel=loglevel)
    session._a2l_db_owner = db  # Keep in-memory DB alive
    return session


def open_existing(
    file_name: str, loglevel: str = "INFO", include_dirs: Sequence[str | os.PathLike[str]] | None = None
) -> model.SessionProxy:
    """Open an existing `.a2ldb` database.

    Parameters
    ----------
    file_name: str
        Name of your database file, resulting from :meth:`import_a2l`.
        Extension `.a2ldb` not needed.

    include_dirs: sequence of str or os.PathLike, optional
        Include directories used if a corrupted database is re-imported.
        See :func:`import_a2l` for the search order.

    Returns
    -------
    SQLAlchemy session object.
    Close the returned session (or use it as context manager) to ensure SQLite WAL
    state is checkpointed and database resources are released.

    Raises
    ------
    OSError
        If database already exists.
    """
    _, path_components = _get_a2lparser_symbols()
    _, db_fn = path_components(in_memory=False, file_name=file_name)

    if not db_fn.exists():
        raise OSError(f"file {db_fn!r} does not exists.")
    else:
        db = model.A2LDatabase(str(db_fn), initialize=False)
        session = db.session
        res = session.query(model.MetaData).first()
        if res:
            session.setup_ifdata_parser(loglevel=loglevel)
            session._a2l_db_owner = db
            return session
        else:
            # Attempt recovery: delete corrupted DB and re-import from corresponding A2L
            a2l_fn, _ = path_components(in_memory=False, file_name=file_name)
            if a2l_fn.suffix.lower() == ".a2ldb":
                a2l_fn = a2l_fn.with_suffix(".a2l")
            try:
                # Ensure the DB file is removed first
                try:
                    session.close()
                    db.close()
                except Exception:
                    pass  # nosec
                if os.path.exists(db_fn):
                    os.remove(db_fn)
                # Re-import
                return import_a2l(
                    file_name=str(a2l_fn),
                    local=False,
                    in_memory=False,
                    remove_existing=False,
                    encoding="latin-1",
                    loglevel=loglevel,
                    progress_bar=True,
                    include_dirs=include_dirs,
                )
            except Exception as e:
                raise InvalidA2LDatabase(
                    f"Database seems to be corrupted (no meta-data). Attempted auto-recovery failed: {e}"
                ) from e


def open_create(
    file_name: str,
    local: bool = False,
    encoding: str = "latin-1",
    loglevel: str = "INFO",
    include_dirs: Sequence[str | os.PathLike[str]] | None = None,
) -> model.SessionProxy:
    """Open or create an A2LDB.

    Close the returned session (or use it as context manager) to ensure SQLite WAL
    state is checkpointed and database resources are released.

    ``include_dirs`` is used when importing or recovering a database; see
    :func:`import_a2l` for the search order.
    """
    _, path_components = _get_a2lparser_symbols()
    a2l_fn, db_fn = path_components(in_memory=False, file_name=file_name)
    if not db_fn.exists():
        return import_a2l(a2l_fn, local=local, encoding=encoding, loglevel=loglevel, include_dirs=include_dirs)
    else:
        return open_existing(a2l_fn, loglevel, include_dirs=include_dirs)


def export_a2l(
    db_name: str, output: TextIOWrapper | str | typing.Any = sys.stdout, encoding: str = "latin1"
) -> None:  # noqa: UP007
    """
    Parameters
    ----------
    file_name: str
        Name of the A2L exported.

    encoding: str
        File encoding like "latin-1" or "utf-8".
    """
    session = open_existing(db_name)
    try:
        data = _render_a2l(session, encoding)
    finally:
        session.close()
    if isinstance(output, TextIOWrapper):
        output.write(data)
    else:
        with open(file=output, mode="w", encoding=encoding, newline="\n") as outf:
            outf.write(data)


class DB:
    """Deprecated: use the module-level functions directly.

    .. deprecated::
        Use :func:`import_a2l`, :func:`open_existing`, :func:`open_create`,
        and :func:`export_a2l` directly instead of this wrapper class.
    """

    def __init__(self, loglevel: str = "") -> None:
        warnings.warn(
            "pya2l.DB is deprecated and will be removed in a future release. "
            "Use the module-level functions import_a2l(), open_existing(), "
            "open_create(), and export_a2l() directly.",
            DeprecationWarning,
            stacklevel=2,
        )
        if loglevel:
            a2l_logger.setLevel(loglevel)

    @staticmethod
    def import_a2l(
        file_name: str,
        debug: bool = False,
        in_memory: bool = False,
        remove_existing: bool = False,
        local: bool = False,
        encoding: str = "latin-1",
        loglevel: str = "INFO",
        progress_bar: bool = True,
        force_overwrite: bool = False,
        output_dir: str | Path | None = None,
        include_dirs: Sequence[str | os.PathLike[str]] | None = None,
    ) -> model.SessionProxy:
        return import_a2l(
            file_name,
            debug,
            in_memory,
            remove_existing,
            local,
            encoding,
            loglevel,
            progress_bar,
            force_overwrite,
            output_dir=output_dir,
            include_dirs=include_dirs,
        )

    @staticmethod
    def open_existing(
        file_name: str, loglevel: str = "INFO", include_dirs: Sequence[str | os.PathLike[str]] | None = None
    ) -> model.SessionProxy:
        return open_existing(file_name, loglevel, include_dirs=include_dirs)

    @staticmethod
    def open_create(
        file_name: str,
        local: bool = False,
        encoding: str = "latin-1",
        loglevel: str = "INFO",
        include_dirs: Sequence[str | os.PathLike[str]] | None = None,
    ) -> model.SessionProxy:
        return open_create(file_name, local, encoding, loglevel, include_dirs=include_dirs)

    @staticmethod
    def export_a2l(db_name: str, output: TextIOWrapper | str | typing.Any = sys.stdout, encoding: str = "latin1"):  # noqa: UP007
        export_a2l(db_name, output, encoding)
