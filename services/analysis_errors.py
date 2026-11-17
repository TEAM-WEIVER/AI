"""Where and why an applicant analysis failed, in the terms of the Spring contract."""

from contextlib import contextmanager

from sqlalchemy.exc import SQLAlchemyError

from modules.portfolio import PortfolioDownloadError


class SubmissionConflictError(ValueError):
    """The same submission version arrived with different content. Retrying cannot fix it."""


@contextmanager
def analysis_stage(stage, code=None):
    """Tag an exception with the stage (and cause) where it first surfaced; inner tags win."""
    try:
        yield
    except Exception as error:
        if not hasattr(error, "analysis_stage"):
            error.analysis_stage = stage
            error.analysis_code = code
        raise


def failure_reason(error):
    """Return (error.stage, error.code) for an exception that ended an analysis request."""
    if isinstance(error, PortfolioDownloadError):
        return "PORTFOLIO_DOWNLOAD", "S3_DOWNLOAD_FAILED"
    stage = getattr(error, "analysis_stage", "ANALYSIS")
    if isinstance(error, SQLAlchemyError):
        return stage, "DB_ERROR"
    return stage, getattr(error, "analysis_code", None) or "INTERNAL"
