"""
DataPilot :: Graceful failure handling for the Streamlit app (spec section 23:
"Handle database failures gracefully. Do not expose internal errors
directly to normal users.").

Streamlit's default behavior on an uncaught exception is to render the
full Python traceback in the UI — useful in development, but exactly
what the spec says not to show a normal user in production. Pages wrap
DB-dependent work in `friendly_errors(...)` so a connectivity blip
becomes a clear one-line message instead of a stack trace, while the
real exception still gets logged for whoever's operating the app.
"""
from __future__ import annotations

import contextlib
from typing import Iterator

import streamlit as st

from config.logging_config import get_logger

log = get_logger(__name__)


@contextlib.contextmanager
def friendly_errors(context: str, *, stop: bool = True) -> Iterator[None]:
    """Wrap a block of DB/pipeline calls. On any exception: log the full
    detail (for the operator), show a short, non-technical message (for
    the user), and halt the rest of the page's script via st.stop() so it
    doesn't go on to reference data that was never loaded.

    context: short human description of what was being attempted, e.g.
        "loading the database schema" — used in both the log line and
        the on-screen message.
    stop: set False for a block whose failure shouldn't halt the whole
        page (e.g. an optional widget deep in a larger page).
    """
    try:
        yield
    except Exception as exc:  # noqa: BLE001
        log.error("Error while %s: %s", context, exc, exc_info=True)
        st.error(
            f"Something went wrong while {context}. This is usually a database "
            f"connectivity issue — check that PostgreSQL is running and your "
            f".env settings are correct, then reload the page.",
            icon="🚨",
        )
        if stop:
            st.stop()
