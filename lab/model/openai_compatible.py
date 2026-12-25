"""Any endpoint that speaks the common chat completions format. Off unless the owner sets it up.

GLASSBOX_BASE_URL, GLASSBOX_MODEL and, if needed, GLASSBOX_API_KEY. The key is read here, at the last
moment. It is taken out of everything that comes back, because a provider may repeat it in an error message, and what
comes back is saved.
"""

import http.client
import os
import urllib.error
import urllib.request


class ModelDown(Exception):
    """No usable answer. The call may still have been billed."""


def complete(request: str) -> str:
    base = os.environ["GLASSBOX_BASE_URL"].rstrip("/")
    headers = {"Content-Type": "application/json"}
    if os.environ.get("GLASSBOX_API_KEY"):
        headers["Authorization"] = f"Bearer {os.environ['GLASSBOX_API_KEY']}"
    call = urllib.request.Request(f"{base}/chat/completions", request.encode(), headers, method="POST")
    try:
        with urllib.request.urlopen(call, timeout=120) as answer:
            return _without_key(answer.read().decode(errors="replace"))
    except urllib.error.HTTPError as error:
        words = _without_key(error.read().decode(errors="replace"))[:300]
        raise ModelDown(f"the model answered {error.code}: {words}") from None
    except (OSError, http.client.HTTPException) as error:
        raise ModelDown(f"no answer from the model ({type(error).__name__})") from None


def _without_key(text: str) -> str:
    key = os.environ.get("GLASSBOX_API_KEY")
    return text.replace(key, "(the key)") if key else text
