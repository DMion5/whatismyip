import json

import pytest

from whatismyip import create_app


@pytest.fixture
def make_app(tmp_path, monkeypatch):
    monkeypatch.delenv("FLASK_HOSTINFO_ALLOWED_ORIGINS", raising=False)

    def factory(allowed_origins=None):
        if allowed_origins is not None:
            monkeypatch.setenv("FLASK_HOSTINFO_ALLOWED_ORIGINS", allowed_origins)
        return create_app(
            {
                "TESTING": True,
                "METRICS_DB_PATH": str(tmp_path / "metrics.sqlite3"),
                "SERVER_URL": "https://myip.example.test",
                "IPV4_SERVER_URL": "http://127.0.0.1:5000",
                "IPV6_SERVER_URL": "https://ipv6.myip.example.test",
            }
        )

    return factory


def test_hostinfo_additional_origins_are_exact_and_credential_free(make_app):
    allowed_origins = [
        "https://prism.example.test",
        "https://preview.example.test:8443",
        "https://[2001:db8::1]:8443",
    ]
    client = make_app(json.dumps(allowed_origins)).test_client()

    for origin in allowed_origins:
        response = client.get("/hostinfo?simulate=oncampus", headers={"Origin": origin})
        assert response.status_code == 200
        assert response.get_json()["client_address"] == "192.0.2.50"
        assert response.headers["Access-Control-Allow-Origin"] == origin
        assert "Origin" in response.vary
        assert "Access-Control-Allow-Credentials" not in response.headers

    for origin in [
        "https://unapproved.example.test",
        "http://prism.example.test",
        "https://prism.example.test.evil.test",
        "https://prismXexampleXtest",
        "https://prism.example.test:8443",
        "https://preview.example.test",
        "https://[2001:db8::2]:8443",
        "null",
    ]:
        response = client.get("/hostinfo?simulate=oncampus", headers={"Origin": origin})
        assert response.status_code == 200
        assert "Access-Control-Allow-Origin" not in response.headers


@pytest.mark.parametrize(
    "additional_origins", [None, "[]", '["https://prism.example.test"]']
)
def test_hostinfo_preserves_myip_origins(make_app, additional_origins):
    client = make_app(additional_origins).test_client()
    for origin in [
        "https://myip.example.test",
        "http://127.0.0.1:5000",
        "https://ipv6.myip.example.test",
    ]:
        response = client.get("/hostinfo?simulate=oncampus", headers={"Origin": origin})
        assert response.headers["Access-Control-Allow-Origin"] == origin
        assert "Access-Control-Allow-Credentials" not in response.headers

    if additional_origins is None or additional_origins == "[]":
        response = client.get(
            "/hostinfo?simulate=oncampus",
            headers={"Origin": "https://prism.example.test"},
        )
        assert "Access-Control-Allow-Origin" not in response.headers


def test_hostinfo_cors_is_limited_to_get_and_hostinfo(make_app):
    origin = "https://prism.example.test"
    client = make_app(json.dumps([origin])).test_client()

    preflight = client.options(
        "/hostinfo?simulate=oncampus",
        headers={"Origin": origin, "Access-Control-Request-Method": "GET"},
    )
    assert preflight.headers["Access-Control-Allow-Origin"] == origin
    assert preflight.headers["Access-Control-Allow-Methods"] == "GET"
    assert "Access-Control-Allow-Credentials" not in preflight.headers

    post_preflight = client.options(
        "/hostinfo?simulate=oncampus",
        headers={"Origin": origin, "Access-Control-Request-Method": "POST"},
    )
    assert "Access-Control-Allow-Methods" not in post_preflight.headers

    for path in ["/health", "/hostinfo-extra", "/dns-result"]:
        response = client.get(path, headers={"Origin": origin})
        assert "Access-Control-Allow-Origin" not in response.headers


@pytest.mark.parametrize(
    "raw_value",
    [
        "https://prism.example.test",
        '["https://prism.example.test"',
        '"https://prism.example.test"',
        '{"origin": "https://prism.example.test"}',
        "null",
        "false",
        "[123]",
        "[*]",
    ],
)
def test_hostinfo_rejects_invalid_list_config(make_app, raw_value):
    with pytest.raises(ValueError, match="HOSTINFO_ALLOWED_ORIGINS"):
        make_app(raw_value)


@pytest.mark.parametrize(
    "origin",
    [
        "*",
        "https://*.example.test",
        "https://prism[0-9].example.test",
        "https://prism.example.test/",
        "https://prism.example.test/hostinfo",
        "https://prism.example.test?x=1",
        "https://prism.example.test#fragment",
        "https://name@prism.example.test",
        "http://prism.example.test",
        "https://",
        "https://prism.example.test:0",
        "https://prism.example.test:65536",
        "https://prism.example.test:abc",
        " https://prism.example.test",
        "https://prism.example.test ",
        "https://prism.examp\tle.test",
        "https://prism..example.test",
    ],
)
def test_hostinfo_rejects_unsafe_origin_config(make_app, origin):
    with pytest.raises(ValueError, match="HOSTINFO_ALLOWED_ORIGINS"):
        make_app(json.dumps(["https://prism.example.test", origin]))
