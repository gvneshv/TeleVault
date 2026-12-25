"""utils/logging_setup.py: the asyncio filter hides exactly one harmless Windows message; the access log never prints a query string."""

import logging

from utils.logging_setup import _ClientResetNoise, _HideQueryStrings


def _record(exc: BaseException | None, message: str) -> logging.LogRecord:
    exc_info = (type(exc), exc, None) if exc is not None else None
    return logging.LogRecord("asyncio", logging.ERROR, __file__, 1, message, None, exc_info)


def _reset(winerror: int | None) -> ConnectionResetError:
    exc = ConnectionResetError("An existing connection was forcibly closed by the remote host")
    if winerror is not None:
        exc.winerror = winerror  # type: ignore[attr-defined]  # only exists on Windows
    return exc


class TestClientResetNoise:
    def test_the_windows_reset_on_a_dead_socket_is_dropped(self):
        record = _record(_reset(10054), "Exception in callback _ProactorBasePipeTransport._call_connection_lost(None)")
        assert _ClientResetNoise().filter(record) is False

    def test_the_same_error_elsewhere_still_shows(self):
        assert _ClientResetNoise().filter(_record(_reset(10054), "Exception in callback something_else()")) is True

    def test_other_windows_error_codes_still_show(self):
        record = _record(_reset(10053), "Exception in callback _ProactorBasePipeTransport._call_connection_lost(None)")
        assert _ClientResetNoise().filter(record) is True

    def test_other_exceptions_and_plain_messages_still_show(self):
        message = "Exception in callback _ProactorBasePipeTransport._call_connection_lost(None)"
        assert _ClientResetNoise().filter(_record(RuntimeError("boom"), message)) is True
        assert _ClientResetNoise().filter(_record(None, "Task was destroyed but it is pending")) is True

    def test_setup_logging_installs_it_on_the_asyncio_logger(self):
        from utils.logging_setup import setup_logging

        logger = logging.getLogger("asyncio")
        before = list(logger.filters)
        try:
            setup_logging("INFO", None)
            assert any(isinstance(f, _ClientResetNoise) for f in logger.filters)
        finally:
            logger.filters[:] = before

def _access(path: str) -> logging.LogRecord:
    """A record shaped like uvicorn's access line: (client, method, full path, http version, status)."""
    return logging.LogRecord("uvicorn.access", logging.INFO, __file__, 1, '%s - "%s %s HTTP/%s" %d', ("127.0.0.1:5000", "GET", path, "1.1", 200), None)


class TestHideQueryStrings:
    def test_the_query_string_is_cut_off_the_request_line(self):
        record = _access("/api/messages?q=my%20secret&page=2")
        assert _HideQueryStrings().filter(record) is True, "the line itself is still logged"
        text = record.getMessage()
        assert "my%20secret" not in text and "page=2" not in text
        assert "GET /api/messages?[hidden] HTTP/1.1" in text and text.endswith("200")

    def test_a_path_without_a_query_is_untouched(self):
        record = _access("/api/health")
        _HideQueryStrings().filter(record)
        assert record.getMessage() == '127.0.0.1:5000 - "GET /api/health HTTP/1.1" 200'

    def test_an_unexpected_record_shape_passes_through(self):
        record = logging.LogRecord("uvicorn.access", logging.INFO, __file__, 1, "plain message?x=1", None, None)
        assert _HideQueryStrings().filter(record) is True and record.getMessage() == "plain message?x=1"

    def test_setup_logging_installs_it_once(self):
        from utils.logging_setup import setup_logging

        logger = logging.getLogger("uvicorn.access")
        before = list(logger.filters)
        try:
            setup_logging("INFO", None)
            setup_logging("INFO", None)
            assert sum(isinstance(f, _HideQueryStrings) for f in logger.filters) == 1
        finally:
            logger.filters[:] = before
