"""Tests for app/components/errors.py.

Uses a small throwaway Streamlit script (written to a temp file) so
friendly_errors can be exercised through a REAL Streamlit script run via
AppTest — this is what actually proves it prevents an uncaught exception
from reaching the user as a raw traceback, not just that the context
manager's Python logic looks right in isolation.
"""
from pathlib import Path

from streamlit.testing.v1 import AppTest

_OK_SCRIPT = """
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
import streamlit as st
from app.components.errors import friendly_errors

with friendly_errors("doing a safe thing"):
    st.write("all good")
st.write("reached the end")
"""

_FAILING_SCRIPT = """
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
import streamlit as st
from app.components.errors import friendly_errors

with friendly_errors("doing a risky thing"):
    raise RuntimeError("simulated database connection failure")
st.write("this line should never run")
"""

_FAILING_SCRIPT_NO_STOP = """
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
import streamlit as st
from app.components.errors import friendly_errors

with friendly_errors("doing an optional risky thing", stop=False):
    raise RuntimeError("simulated failure")
st.write("execution continued past the failure")
"""


def _write_and_run(tmp_path: Path, script: str):
    # AppTest resolves relative paths against the caller's file, so use
    # an absolute path here rather than tmp_path directly.
    script_path = tmp_path / "throwaway_page.py"
    script_path.write_text(script)
    at = AppTest.from_file(str(script_path.resolve()))
    at.run(timeout=30)
    return at


def test_friendly_errors_lets_successful_block_through(tmp_path):
    at = _write_and_run(tmp_path, _OK_SCRIPT)
    assert not at.exception
    texts = [w.value for w in at.text] if at.text else []
    all_text = " ".join(texts) + " ".join(m.value for m in at.markdown)
    assert "all good" in all_text
    assert "reached the end" in all_text


def test_friendly_errors_catches_exception_and_shows_no_traceback(tmp_path):
    at = _write_and_run(tmp_path, _FAILING_SCRIPT)
    # The whole point: no uncaught exception should reach AppTest/the user.
    assert not at.exception
    assert len(at.error) == 1
    assert "simulated database connection failure" not in at.error[0].value
    assert "doing a risky thing" in at.error[0].value


def test_friendly_errors_stops_script_by_default(tmp_path):
    at = _write_and_run(tmp_path, _FAILING_SCRIPT)
    all_markdown = " ".join(m.value for m in at.markdown)
    assert "this line should never run" not in all_markdown


def test_friendly_errors_can_continue_when_stop_is_false(tmp_path):
    at = _write_and_run(tmp_path, _FAILING_SCRIPT_NO_STOP)
    assert not at.exception
    assert len(at.error) == 1
    all_markdown = " ".join(m.value for m in at.markdown)
    assert "execution continued past the failure" in all_markdown
