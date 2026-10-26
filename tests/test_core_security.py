"""Core tests: SSRF/redirect/private host policy, size cap, redaction, paths, DNS pinning."""
import os
import tempfile
import unittest
from unittest import mock

from radar import security


class FakeResponse:
    def __init__(self, status, headers=None, body=b""):
        self.status = status
        self._headers = headers or {}
        self._body = body
        self._pos = 0

    def read(self, n=-1):
        if n is None or n < 0:
            chunk = self._body[self._pos:]
        else:
            chunk = self._body[self._pos:self._pos + n]
        self._pos += len(chunk)
        return chunk

    def getheaders(self):
        return list(self._headers.items())

    def getheader(self, name, default=None):
        return self._headers.get(name.lower(), default)


class FakeConn:
    def __init__(self, host, port, use_https, timeout):
        self.host = host
        self.port = port
        self.use_https = use_https
        self.timeout = timeout
        self.requests = []
        self.closed = False

    def request(self, method, path, body=None, headers=None):
        self.requests.append({"method": method, "path": path, "body": body, "headers": headers})

    def set_response(self, resp):
        self._resp = resp

    def getresponse(self):
        return self._resp

    def close(self):
        self.closed = True


class TestSafeUrl(unittest.TestCase):
    def test_rejects_non_http_schemes(self):
        for bad in ("ftp://example.com", "file:///etc/passwd", "gopher://x"):
            with self.assertRaises(security.SecurityError):
                security.safe_url(bad)

    def test_rejects_private_and_userinfo(self):
        for bad in (
            "http://localhost/", "http://127.0.0.1/", "http://10.0.0.5/",
            "http://169.254.169.254/latest/", "http://[::1]/", "http://192.168.1.1/",
            "http://user:pass@example.com/", "http://nicolas.local/",
        ):
            with self.assertRaises(security.SecurityError, msg=bad):
                security.safe_url(bad)

    def test_accepts_public_https(self):
        out = security.safe_url("https://Example.com/a/b?x=1#frag")
        self.assertTrue(out.startswith("https://example.com/"))


class TestSafeRequest(unittest.TestCase):
    def setUp(self):
        self._patcher = mock.patch.object(security, "_connect_pinned")
        self._connect = self._patcher.start()
        self.addCleanup(self._patcher.stop)

    def test_redirect_to_private_blocked(self):
        # Unpatch _connect_pinned so real resolution runs and rejects private IP.
        self._patcher.stop()
        def fake_gai(host, port):
            return [(2, 1, 6, "", ("169.254.169.254", 0))]
        with mock.patch.object(security, "_getaddrinfo", fake_gai):
            with self.assertRaises(security.SecurityError):
                security.safe_request("GET", "http://evil.example.com/redir")

    def test_response_size_cap(self):
        body = b"x" * (3_000_000)
        conn = FakeConn("public.example", 80, False, 20)
        conn.set_response(FakeResponse(200, {}, body))
        self._connect.return_value = conn
        with self.assertRaises(security.FetchError):
            security.safe_fetch("http://public.example/", max_bytes=2_000_000)

    def test_post_body_supported(self):
        conn = FakeConn("api.example", 443, True, 20)
        conn.set_response(FakeResponse(200, {}, b"ok"))
        self._connect.return_value = conn
        security.safe_request("POST", "https://api.example/x", body=b'{"q":1}')
        self.assertEqual(conn.requests[0]["body"], b'{"q":1}')


class TestSensitiveHeaderStrip(unittest.TestCase):
    def setUp(self):
        self._patcher = mock.patch.object(security, "_connect_pinned")
        self._connect = self._patcher.start()
        self.addCleanup(self._patcher.stop)

    def test_authorization_stripped_on_cross_origin(self):
        conns = []
        def fake_connect(host, port, use_https, timeout):
            c = FakeConn(host, port, use_https, timeout)
            if host == "a.example":
                c.set_response(FakeResponse(302, {"Location": "http://b.example/final"}, b""))
            else:
                c.set_response(FakeResponse(200, {}, b"ok"))
            conns.append(c)
            return c
        self._connect.side_effect = fake_connect
        security.safe_request("GET", "http://a.example/start",
                              headers={"Authorization": "Bearer secret", "X-API-Key": "k"})
        self.assertEqual(len(conns), 2)
        final_headers = conns[1].requests[0]["headers"]
        self.assertNotIn("Authorization", final_headers)
        self.assertNotIn("X-Api-Key", final_headers)

    def test_https_downgrade_blocked(self):
        conn = FakeConn("good.example", 443, True, 20)
        conn.set_response(FakeResponse(302, {"Location": "http://evil.example/down"}, b""))
        self._connect.return_value = conn
        with self.assertRaises(security.SecurityError):
            security.safe_request("GET", "https://good.example/start")


class TestDNSRebinding(unittest.TestCase):
    def test_host_resolving_to_private_ip_rejected(self):
        def fake_gai(host, port):
            return [(2, 1, 6, "", ("169.254.169.254", 0))]
        with mock.patch.object(security, "_getaddrinfo", fake_gai):
            with self.assertRaises(security.SecurityError):
                security._resolve_public_ips("attacker.example")

    def test_host_resolving_to_public_ip_allowed(self):
        def fake_gai(host, port):
            return [(2, 1, 6, "", ("93.184.216.34", 0))]
        with mock.patch.object(security, "_getaddrinfo", fake_gai):
            ips = security._resolve_public_ips("example.com")
            self.assertIn("93.184.216.34", ips)

    def test_pinned_connection_uses_validated_ip(self):
        seen = {}
        class PinConn:
            def __init__(self, host, port, use_https, timeout):
                seen["host"] = host
                seen["port"] = port
                self.requests = []
                self._resp = FakeResponse(200, {}, b"ok")
            def request(self, *a, **kw): pass
            def getresponse(self): return self._resp
            def close(self): pass
        with mock.patch.object(security, "_connect_pinned", PinConn):
            security.safe_request("GET", "http://example.com/")
        # host passed to connector should be original hostname for SNI/Host.
        self.assertEqual(seen["host"], "example.com")


class TestPublicRecord(unittest.TestCase):
    def test_redacts_contacts_and_secrets(self):
        rec = {
            "name": "Acme Robotics",
            "website": "https://acme.example",
            "contact_email": "founder@acme.example",
            "team": [{"name": "Jane", "linkedin": "https://linkedin.com/in/jane",
                      "twitter": "https://x.com/jane"}],
            "note": "mail founder@acme.example or see https://twitter.com/acme",
            "api_key": "sk-abcdef123456",
        }
        out = security.public_record(rec)
        self.assertEqual(out["name"], "Acme Robotics")
        self.assertEqual(out["contact_email"], "[redacted]")
        self.assertEqual(out["team"][0]["linkedin"], "[redacted]")
        self.assertEqual(out["api_key"], "[redacted]")
        self.assertNotIn("founder@acme.example", str(out))
        self.assertNotIn("linkedin.com/in/jane", str(out))
        self.assertNotIn("sk-abcdef", str(out))

    def test_input_not_mutated(self):
        rec = {"contact_email": "a@b.example"}
        security.public_record(rec)
        self.assertEqual(rec["contact_email"], "a@b.example")

    def test_numeric_metrics_preserved(self):
        rec = {
            "input_tokens": 1234,
            "output_tokens": 567,
            "cache_read_tokens": 89,
            "cache_write_tokens": 12,
            "requests": 10,
            "cost_usd": 0.012,
            "caps": {"requests": 500},
            "used": {"output_tokens": 200},
        }
        out = security.public_record(rec)
        self.assertEqual(out["input_tokens"], 1234)
        self.assertEqual(out["output_tokens"], 567)
        self.assertEqual(out["cache_read_tokens"], 89)
        self.assertEqual(out["used"]["output_tokens"], 200)

    def test_real_token_string_still_redacted(self):
        rec = {"api_token": "sk-abcdef123456", "auth_token": "Bearer xyz"}
        out = security.public_record(rec)
        self.assertEqual(out["api_token"], "[redacted]")
        self.assertEqual(out["auth_token"], "[redacted]")


class TestPrivatePath(unittest.TestCase):
    def test_rejects_repo_paths(self):
        repo = tempfile.mkdtemp()
        open(os.path.join(repo, "marker"), "w").close()
        with self.assertRaises(security.SecurityError):
            security.ensure_private_path(os.path.join(repo, "deep", "store.sqlite3"), repo=repo)
        with self.assertRaises(security.SecurityError):
            security.ensure_private_path(
                os.path.join(repo, "a", "..", "b", "store.sqlite3"), repo=repo)

    def test_accepts_outside_repo(self):
        repo = tempfile.mkdtemp()
        fd, path = tempfile.mkstemp(suffix=".sqlite3")
        os.close(fd)
        os.unlink(path)
        out = security.ensure_private_path(path, repo=repo)
        self.assertEqual(str(out), path)


if __name__ == "__main__":
    unittest.main()
