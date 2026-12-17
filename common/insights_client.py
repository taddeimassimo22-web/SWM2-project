"""HTTP/JSON client for the stateless insights service."""

import os

import requests


MICROSERVICE_URL = os.environ.get("MICROSERVICE_URL", "http://insights-service:5001").rstrip("/")
MICROSERVICE_TIMEOUT = float(os.environ.get("MICROSERVICE_TIMEOUT", "5"))


class InsightsServiceError(RuntimeError):
    """The insights service could not provide a valid response."""


def analyze_match(*, output, query_filename, context=None):
    payload = {"output": output, "query_filename": query_filename}
    if context is not None:
        payload["context"] = context
    try:
        response = requests.post(
            f"{MICROSERVICE_URL}/analyze",
            json=payload,
            timeout=MICROSERVICE_TIMEOUT,
        )
    except requests.Timeout as exc:
        raise InsightsServiceError("insights service timed out") from exc
    except requests.RequestException as exc:
        raise InsightsServiceError(f"insights service unavailable: {exc}") from exc
    if not 200 <= response.status_code < 300:
        raise InsightsServiceError(f"insights service returned HTTP {response.status_code}")
    try:
        result = response.json()
    except ValueError as exc:
        raise InsightsServiceError("insights service returned invalid JSON") from exc
    if not isinstance(result, dict):
        raise InsightsServiceError("insights service returned an invalid response")
    return result
