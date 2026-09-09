"""
Azure Functions binding layer for the SSL Certificate Monitor.

Thin by design: parse, delegate to ssl_api, serialize. All logic worth testing
lives in ssl_api.py, which has no Azure dependency.

Auth is AuthLevel.FUNCTION — callers present a function key as the
`x-functions-key` header. The underlying tool has no auth of its own, so this
is the only access control in front of it.
"""

import json
import logging

import azure.functions as func

from ssl_api import ValidationError, check_many, check_one

app = func.FunctionApp(http_auth_level=func.AuthLevel.FUNCTION)

logger = logging.getLogger(__name__)


def _json(body: dict | list, status: int = 200) -> func.HttpResponse:
    return func.HttpResponse(
        json.dumps(body), status_code=status, mimetype="application/json"
    )


def _error(message: str, status: int) -> func.HttpResponse:
    return _json({"error": message}, status)


@app.route(route="v1/certificates", methods=["GET"])
def get_certificate(req: func.HttpRequest) -> func.HttpResponse:
    try:
        result = check_one(req.params.get("domain"), req.params.get("port"))
    except ValidationError as exc:
        # 400, not 500: the caller can fix this. Distinguishing the two matters
        # because a 500 tells the agent the monitor is broken, and it will
        # escalate a typo as an infrastructure fault.
        return _error(str(exc), 400)
    except Exception:
        # check_domain() catches its own network errors and returns
        # status ERROR, so reaching here means something unexpected. Log the
        # detail, return a generic message — the response reaches an end user
        # through the agent, and internal hostnames or stack frames do not
        # belong there.
        logger.exception("unhandled error checking certificate")
        return _error("internal error checking certificate", 500)

    return _json(result)


@app.route(route="v1/certificates/batch", methods=["POST"])
def check_certificate_batch(req: func.HttpRequest) -> func.HttpResponse:
    try:
        body = req.get_json()
    except ValueError:
        return _error("request body must be JSON", 400)

    if not isinstance(body, dict):
        return _error('request body must be an object with a "domains" key', 400)

    try:
        results = check_many(body.get("domains"), body.get("port"))
    except ValidationError as exc:
        return _error(str(exc), 400)
    except Exception:
        logger.exception("unhandled error checking certificate batch")
        return _error("internal error checking certificates", 500)

    return _json(results)


@app.route(route="v1/health", methods=["GET"], auth_level=func.AuthLevel.ANONYMOUS)
def health(req: func.HttpRequest) -> func.HttpResponse:
    """
    Liveness only — deliberately does not perform a TLS check.

    A health probe that reaches out to the internet fails when the internet
    fails, which turns an egress problem into a false "app is down" and sends
    whoever is on call to the wrong place.
    """
    return _json({"status": "ok"})
