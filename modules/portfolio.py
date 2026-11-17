"""Download a private S3 portfolio and extract bounded, page-labelled PDF text."""

from contextlib import closing
import re
from urllib.parse import unquote, urlsplit


MAX_PDF_BYTES = 10 * 1024 * 1024


class PortfolioProcessingError(ValueError):
    """A problem with the portfolio file itself; retrying cannot fix it.

    Safe error text: never include S3 URLs, provider errors, or document content.
    `issue` is the portfolio_issue value reported to Spring.
    """

    def __init__(self, message, issue="unreadable"):
        super().__init__(message)
        self.issue = issue


class PortfolioDownloadError(Exception):
    """The S3 download failed (outage, credentials, network). Retry; do not report a file issue."""


def parse_s3_location(file_key: str) -> tuple[str, str]:
    """Accept S3 URIs and AWS virtual-hosted/path-style HTTPS object URLs only."""
    try:
        url = urlsplit(file_key)
        if url.query or url.fragment or url.username or url.password or url.port:
            raise ValueError

        host = url.hostname or ""
        if url.scheme == "s3":
            bucket, key = host, url.path.lstrip("/")
        elif url.scheme == "https":
            match = re.fullmatch(
                r"(?:(?P<bucket>.+)\.)?s3(?:[.-][a-z0-9-]+)?\.amazonaws\.com(?:\.cn)?",
                host,
            )
            if not match:
                raise ValueError
            bucket = match.group("bucket")
            key = url.path.lstrip("/")
            if bucket is None:
                bucket, key = key.split("/", 1)
        else:
            raise ValueError

        key = unquote(key)
        if not re.fullmatch(r"[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]", bucket):
            raise ValueError
        if not key.startswith("portfolios/") or not key.lower().endswith(".pdf"):
            raise ValueError
        return bucket, key
    except (ValueError, TypeError):
        raise PortfolioProcessingError("Expected an S3 portfolio PDF object URL.") from None


def download_portfolio_pdf(file_key: str) -> bytes:
    """Bounded private download for the page-aware extractor."""
    bucket, key = parse_s3_location(file_key)
    return download_s3_portfolio_pdf(bucket, key)


def download_s3_portfolio_pdf(bucket: str, key: str, version_id: str | None = None) -> bytes:
    """Use Spring's already-decoded object key verbatim."""
    if (not isinstance(bucket, str)
            or not re.fullmatch(r"[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]", bucket)
            or not isinstance(key, str) or not key.startswith("portfolios/")
            or not key.lower().endswith(".pdf") or len(key.encode("utf-8")) > 1024):
        raise PortfolioProcessingError("Invalid portfolio S3 location.")

    # Lazy imports keep AWS clients and credentials out of module initialization.
    import boto3
    from botocore.config import Config

    try:
        with closing(boto3.client("s3", config=Config(
            connect_timeout=5,
            read_timeout=30,
            retries={"max_attempts": 2},
        ))) as client:
            location = {"Bucket": bucket, "Key": key}
            if version_id is not None:
                location["VersionId"] = version_id
            response = client.get_object(**location)
            with closing(response["Body"]) as body:
                if response.get("ContentLength", 0) > MAX_PDF_BYTES:
                    raise PortfolioProcessingError("Portfolio PDF exceeds the 10 MiB limit.")
                content = body.read(MAX_PDF_BYTES + 1)
    except PortfolioProcessingError:
        raise
    except Exception:
        raise PortfolioDownloadError("Could not download the portfolio PDF from S3.") from None

    if not content or len(content) > MAX_PDF_BYTES:
        raise PortfolioProcessingError("Portfolio PDF is empty or exceeds the 10 MiB limit.")
    if not content.startswith(b"%PDF-"):
        raise PortfolioProcessingError("Portfolio object is not a PDF.")
    return content
