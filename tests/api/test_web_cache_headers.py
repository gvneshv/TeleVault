"""The web files are revalidated on every load (api/server.py _WebStaticFiles): a stale lazily-loaded module must not survive an update."""

import pytest


@pytest.mark.parametrize("path", ["/index.html", "/js/views/admin.js", "/js/lib/admin-storage.js", "/css/base.css", "/sw.js"])
def test_web_files_must_be_revalidated(client, path):
    resp = client.get(path)
    assert resp.status_code == 200
    assert resp.headers["cache-control"] == "no-cache"


def test_a_missing_page_is_not_cached_as_found(client):
    resp = client.get("/no-such-page")
    assert resp.status_code == 404


def test_an_unchanged_file_costs_a_304_not_a_download(client):
    first = client.get("/js/views/admin.js")
    again = client.get("/js/views/admin.js", headers={"If-None-Match": first.headers["etag"]})
    assert again.status_code == 304
