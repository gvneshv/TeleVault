"""utils/push_endpoints.py: only the browser vendors' push services may be posted to (server-side request forgery guard)."""

import pytest

from utils.push_endpoints import is_allowed_endpoint


@pytest.mark.parametrize(
    "url",
    [
        "https://fcm.googleapis.com/fcm/send/abc:def",
        "https://updates.push.services.mozilla.com/wpush/v2/gAAAA",
        "https://web.push.apple.com/QGg",
        "https://wns2-par02p.notify.windows.com/w/?token=abc",
        "https://fcm.googleapis.com:443/fcm/send/x",
        "https://FCM.GoogleAPIs.com/fcm/send/x",
    ],
)
def test_the_vendor_push_services_are_allowed(url):
    assert is_allowed_endpoint(url)


@pytest.mark.parametrize(
    "url",
    [
        "",
        "http://fcm.googleapis.com/fcm/send/x",  # not https
        "https://localhost/x",
        "https://127.0.0.1/x",
        "https://169.254.169.254/latest/meta-data",  # a cloud metadata address
        "https://10.0.0.5:5432/",
        "https://evil.example.com/",
        "https://googleapis.com.evil.example/x",  # suffix trick
        "https://evilgoogleapis.com/x",  # not a subdomain
        "https://fcm.googleapis.com@evil.example.com/x",  # credentials trick: the host is evil.example.com
        "https://user:pw@fcm.googleapis.com/x",
        "https://fcm.googleapis.com:8443/x",
        "https://fcm.googleapis.com:notaport/x",
        "ftp://fcm.googleapis.com/x",
        "//fcm.googleapis.com/x",
        "https://fcm.googleapis.com/" + "a" * 3000,
    ],
)
def test_anything_else_is_refused(url):
    assert not is_allowed_endpoint(url)
