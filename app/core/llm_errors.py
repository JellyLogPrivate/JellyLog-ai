import logging


def log_llm_failure(
    logger: logging.Logger, operation: str, attempt: int, error: Exception,
) -> None:
    status = None
    for value in (
        getattr(error, "code", None),
        getattr(error, "status_code", None),
        getattr(getattr(error, "response", None), "status_code", None),
    ):
        if type(value) is int and 100 <= value <= 599:
            status = value
            break
    logger.warning(
        "%s attempt %d failed: error_type=%s http_status=%s",
        operation, attempt, type(error).__name__, status,
    )
