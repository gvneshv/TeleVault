"""
Which subscription addresses the server is willing to post to.

Why this matters (security)
---------------------------
A subscription's `endpoint` is a URL that the browser chose and the SERVER then requests.
If any logged-in account could hand over any URL,
the server would become a way to send requests to machines only it can reach (its own database port, a cloud metadata address, the router):
server-side request forgery.
So only addresses on the push services of the browser vendors are accepted: https, the standard port, no credentials in the URL.

The list is the services I know of:
Google (Chrome, Edge, Brave, Samsung Internet and Android browsers use it), Mozilla (Firefox), Apple (Safari) and Microsoft (older Edge).
I am not certain it is complete; a browser with another service is refused with a clear reason and the list is one line to extend.
"""

from urllib.parse import urlsplit

# A host matches when it IS one of these or ends with "." + one of these.
ALLOWED_PUSH_DOMAINS = (
    "googleapis.com",  # fcm.googleapis.com
    "push.services.mozilla.com",  # updates.push.services.mozilla.com
    "push.apple.com",  # web.push.apple.com
    "notify.windows.com",  # *.notify.windows.com
)

MAX_ENDPOINT_LENGTH = 2048


def is_allowed_endpoint(url: str) -> bool:
    if not url or len(url) > MAX_ENDPOINT_LENGTH:
        return False
    try:
        parts = urlsplit(url)
        port = parts.port  # raises ValueError on a malformed port
    except ValueError:
        return False
    if parts.scheme != "https" or parts.username or parts.password or port not in (None, 443):
        return False
    host = (parts.hostname or "").lower().rstrip(".")
    return any(host == domain or host.endswith("." + domain) for domain in ALLOWED_PUSH_DOMAINS)
