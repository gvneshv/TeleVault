"""utils/logging_setup.py: the asyncio filter hides exactly one harmless Windows message and nothing else."""

import logging

from utils.logging_setup import _ClientResetNoise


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