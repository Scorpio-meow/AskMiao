
import asyncio
import codecs
import encodings
import ipaddress
import re
import threading
import time
from unittest.mock import AsyncMock, patch, MagicMock
import zlib
import h11
import httpcore
import httpcore2
import httpx
import httpx2
import pytest
from app.core import ssrf_protection
from app.core.limits import MAX_CHUNKS_WITHOUT_PAUSE, MAX_DNS_LOOKUPS_PER_USER, MAX_INFLATED_CHUNK_BYTES
from app.core.personal_llm_transport import PersonalLlmHttpx2Transport, PersonalLlmTransport
from app.core.request_context import begin_request, bind_request_user
from app.core.ssrf_protection import (
    DISALLOWED_IPV6_NETWORKS,
    DnsPool,
    is_ip_disallowed,
    validate_url_ssrf,
    safe_fetch_text,
    SSRFProtectionError,
    InflatedStream,
    SSRFSafeHttpx2Transport,
    SSRFSafeTransport,
)
from app.services.openapi_parser import OpenApiParser
def test_ip_disallowed_private_ipv4():
    private_ips = [
        "10.0.0.1",
        "10.255.255.254",
        "172.16.0.1",
        "172.31.255.255",
        "192.168.0.1",
        "192.168.1.100",
        "192.168.255.254",
    ]
    for ip in private_ips:
        disallowed, reason = is_ip_disallowed(ip)
        assert disallowed is True, f"應該封鎖私有 IP: {ip}"
        assert "私有" in reason or "禁止網段" in reason
def test_ip_disallowed_loopback_and_special():
    special_ips = [
        "127.0.0.1",
        "127.0.0.2",
        "127.255.255.255",
        "0.0.0.0",
        "169.254.169.254",
        "169.254.1.1",
        "100.64.0.1",
        "192.0.2.1",
        "198.51.100.1",
        "203.0.113.1",
        "224.0.0.1",
        "240.0.0.1",
        "255.255.255.255",
    ]
    for ip in special_ips:
        disallowed, reason = is_ip_disallowed(ip)
        assert disallowed is True, f"應該封鎖特殊/迴路 IP: {ip}"
def test_ip_disallowed_ipv6():
    ipv6_blocked = [
        "::1",
        "::",
        "fe80::1",
        "fc00::1",
        "fd12:3456:789a::1",
        "ff02::1",
        "::ffff:127.0.0.1",
        "::ffff:169.254.169.254",
        "::ffff:10.0.0.1",
        "::ffff:192.168.1.1",
    ]
    for ip in ipv6_blocked:
        disallowed, reason = is_ip_disallowed(ip)
        assert disallowed is True, f"應該封鎖 IPv6 IP: {ip}"
def test_embedded_ipv4_ranges_are_listed_explicitly():
    for ip in ("2002:7f00:1::", "2002:a9fe:a9fe::1", "64:ff9b:1::a9fe:a9fe", "64:ff9b::a00:1"):
        address = ipaddress.ip_address(ip)
        assert any(address in net for net in DISALLOWED_IPV6_NETWORKS), ip
        assert is_ip_disallowed(ip)[0] is True, ip
def test_ip_allowed_public_ips():
    public_ips = [
        "8.8.8.8",
        "1.1.1.1",
        "93.184.216.34",
        "140.82.112.4",
        "2606:4700:4700::1111",
    ]
    for ip in public_ips:
        disallowed, reason = is_ip_disallowed(ip)
        assert disallowed is False, f"合法的公開 IP 不應被封鎖: {ip}, reason={reason}"
@pytest.mark.anyio
async def test_validate_url_disallowed_schemes():
    invalid_urls = [
        "file:///etc/passwd",
        "ftp://ftp.example.com/files",
        "gopher://evil.com:70/1",
        "dict://dict.org/d:word",
        "ldap://localhost:389",
        "javascript:alert(1)",
    ]
    for u in invalid_urls:
        is_safe, reason, _ = await validate_url_ssrf(u, DnsPool.CONFIGURED_ENDPOINT)
        assert is_safe is False
        assert "協定" in reason or "格式" in reason
@pytest.mark.anyio
async def test_validate_url_disallowed_hostnames():
    blocked_hosts = [
        "http://localhost/openapi.json",
        "http://localhost:8080/spec.yaml",
        "https://localhost.localdomain/api",
        "http://test.localhost/docs",
        "http://api.local/spec",
        "http://db.internal/metrics",
        "http://server.lan/v1",
        "http://metadata.google.internal/computeMetadata/v1/",
    ]
    for u in blocked_hosts:
        is_safe, reason, _ = await validate_url_ssrf(u, DnsPool.CONFIGURED_ENDPOINT)
        assert is_safe is False
        assert "保留" in reason or "內部" in reason or "主機" in reason
@pytest.mark.anyio
async def test_validate_url_direct_private_ips():
    blocked_ip_urls = [
        "http://127.0.0.1:8000/api",
        "http://127.0.0.1/openapi.json",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.1:8080/swagger.json",
        "http://192.168.1.1/admin",
        "http://172.16.1.1/openapi.json",
        "http://[::1]:8080/spec",
    ]
    for u in blocked_ip_urls:
        is_safe, reason, _ = await validate_url_ssrf(u, DnsPool.CONFIGURED_ENDPOINT)
        assert is_safe is False
        assert "IP" in reason or "禁止" in reason or "主機" in reason
@pytest.mark.anyio
async def test_validate_url_userinfo_blocked():
    u = "http://admin:secret@example.com/api"
    is_safe, reason, _ = await validate_url_ssrf(u, DnsPool.CONFIGURED_ENDPOINT)
    assert is_safe is False
    assert "Userinfo" in reason or "帳號密碼" in reason
@pytest.mark.anyio
async def test_validate_url_dangerous_ports():
    dangerous_port_urls = [
        "http://example.com:22/",
        "http://example.com:3306/",
        "http://example.com:6379/",
        "http://example.com:5432/",
        "http://example.com:27017/",
    ]
    for u in dangerous_port_urls:
        is_safe, reason, _ = await validate_url_ssrf(u, DnsPool.CONFIGURED_ENDPOINT)
        assert is_safe is False
        assert "連接埠" in reason or "連接" in reason
@pytest.mark.anyio
async def test_validate_url_valid_public_domain():
    mock_ips = [ipaddress.ip_address("93.184.216.34")]
    with patch("app.core.ssrf_protection.resolve_hostname", new_callable=AsyncMock) as mock_dns:
        mock_dns.return_value = mock_ips
        is_safe, reason, parsed = await validate_url_ssrf("https://example.com/openapi.json", DnsPool.CONFIGURED_ENDPOINT)
        assert is_safe is True
        assert reason == ""
        assert parsed is not None
        assert parsed.hostname == "example.com"
@pytest.mark.anyio
async def test_safe_fetch_text_blocks_ssrf():
    with pytest.raises(SSRFProtectionError):
        await safe_fetch_text("http://127.0.0.1:8000/secret.json", DnsPool.USER_URL)
    with pytest.raises(SSRFProtectionError):
        await safe_fetch_text("http://169.254.169.254/latest/meta-data/", DnsPool.USER_URL)
    with pytest.raises(SSRFProtectionError):
        await safe_fetch_text("file:///etc/passwd", DnsPool.USER_URL)
@pytest.mark.anyio
async def test_safe_fetch_text_blocks_redirect_to_private_ip():
    mock_public_ips = [ipaddress.ip_address("93.184.216.34")]
    with patch("app.core.ssrf_protection.resolve_hostname", new_callable=AsyncMock) as mock_dns:
        mock_dns.return_value = mock_public_ips
        mock_response_302 = MagicMock()
        mock_response_302.status_code = 302
        mock_response_302.headers = {"Location": "http://169.254.169.254/latest/meta-data/"}
        mock_response_302.aclose = AsyncMock()
        with patch("httpx.AsyncClient.send", new_callable=AsyncMock) as mock_send:
            mock_send.return_value = mock_response_302
            with pytest.raises(SSRFProtectionError) as exc_info:
                await safe_fetch_text("https://example.com/redirect-to-metadata", DnsPool.USER_URL)
            assert "SSRF 防護" in str(exc_info.value)
            assert "169.254.169.254" in str(exc_info.value) or "禁止" in str(exc_info.value)
@pytest.mark.anyio
async def test_safe_fetch_text_size_limit():
    mock_public_ips = [ipaddress.ip_address("93.184.216.34")]
    with patch("app.core.ssrf_protection.resolve_hostname", new_callable=AsyncMock) as mock_dns:
        mock_dns.return_value = mock_public_ips
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.headers = {"Content-Length": "20000000"}
        mock_response.aclose = AsyncMock()
        with patch("httpx.AsyncClient.send", new_callable=AsyncMock) as mock_send:
            mock_send.return_value = mock_response
            with pytest.raises(ValueError) as exc_info:
                await safe_fetch_text("https://example.com/large_spec.json", DnsPool.USER_URL, max_size_bytes=10 * 1024 * 1024)
            assert "過大" in str(exc_info.value) or "超過限制" in str(exc_info.value)
@pytest.mark.anyio
async def test_openapi_parser_ssrf_protection():
    malicious_inputs = [
        "http://127.0.0.1:8000/openapi.json",
        "http://localhost:5000/swagger.yaml",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.1/spec.json",
        "http://192.168.1.1/api-docs",
    ]
    for url in malicious_inputs:
        with pytest.raises(ValueError) as exc_info:
            await OpenApiParser.parse(url, None, [])
        assert "安全防護" in str(exc_info.value) or "SSRF" in str(exc_info.value) or "失敗" in str(exc_info.value)
@pytest.mark.anyio
async def test_openapi_parser_valid_text_still_works():
    valid_spec = """
openapi: 3.0.0
info:
  title: Safe Test API
  version: 1.0.0
paths:
  /test:
    get:
      summary: Safe Endpoint
      responses:
        '200':
          description: OK
"""
    res = await OpenApiParser.parse(valid_spec, None, [])
    assert res["title"] == "Safe Test API"
    assert res["version"] == "openapi_3.0"
    assert len(res["endpoints"]) == 1
class RecordedStream(httpx.AsyncByteStream, httpx2.AsyncByteStream):
    def __init__(self, *chunks):
        self.chunks = chunks
        self.closed = False
    async def __aiter__(self):
        for chunk in self.chunks:
            yield chunk
    async def aclose(self):
        self.closed = True
def compressed(data, window_bits):
    compressor = zlib.compressobj(9, zlib.DEFLATED, window_bits)
    return compressor.compress(data) + compressor.flush()
@pytest.mark.anyio
@pytest.mark.parametrize("encoding, window_bits", [("gzip", 31), ("x-gzip", 31), ("deflate", 15), ("deflate", -15)])
async def test_compressed_responses_are_expanded_in_small_pieces(upstream, public_dns, encoding, window_bits):
    page = b"a" * (1024 * 1024)
    upstream["handler"] = lambda request: httpx.Response(200, headers={"Content-Encoding": encoding}, stream=RecordedStream(compressed(page, window_bits)))
    async with httpx.AsyncClient(transport=SSRFSafeTransport(DnsPool.USER_URL)) as client:
        async with client.stream("GET", "https://example.com/") as response:
            pieces = [piece async for piece in response.aiter_bytes()]
    assert b"".join(pieces) == page
    assert max(map(len, pieces)) <= MAX_INFLATED_CHUNK_BYTES
    assert upstream["sent"][0].headers["accept-encoding"] == "gzip, deflate"
@pytest.mark.anyio
async def test_reading_a_page_stops_at_the_expanded_size(upstream, public_dns):
    body = compressed(b"a" * (1024 * 1024), 31)
    upstream["handler"] = lambda request: httpx.Response(200, headers={"Content-Encoding": "gzip"}, stream=RecordedStream(body))
    with pytest.raises(ValueError, match="超過限制"):
        await safe_fetch_text("https://example.com/", DnsPool.USER_URL, max_size_bytes=100_000)
    assert len(await safe_fetch_text("https://example.com/", DnsPool.USER_URL)) == 1024 * 1024
@pytest.mark.anyio
@pytest.mark.parametrize("window_bits, split", [(31, 1), (31, 7), (15, 7), (-15, 7)])
async def test_expanding_gives_the_same_bytes_as_the_http_library(window_bits, split):
    page = "資訊安全政策 ".encode() * 5_000
    body = compressed(page, window_bits)
    encoding = "gzip" if window_bits == 31 else "deflate"
    chunks = [body[start:start + split * 97] for start in range(0, len(body), split * 97)]
    ours = b"".join([piece async for piece in InflatedStream(RecordedStream(*chunks), encoding, httpx.DecodingError)])
    assert ours == httpx.Response(200, headers={"Content-Encoding": encoding}, content=body).content == page
@pytest.mark.anyio
@pytest.mark.parametrize("encoding", ["zstd", "br", "compress", "x-compress", "UTF-8, zstd", "gzip, gzip", "gzip, zstd"])
@pytest.mark.parametrize("library, transport_class", [(httpx, SSRFSafeTransport), (httpx2, SSRFSafeHttpx2Transport)])
async def test_other_compression_formats_are_refused_before_reading(monkeypatch, public_dns, library, transport_class, encoding):
    stream = RecordedStream(b"x")
    async def send(self, request):
        return library.Response(200, headers={"Content-Encoding": encoding}, stream=stream)
    monkeypatch.setattr(library.AsyncHTTPTransport, "handle_async_request", send)
    async with library.AsyncClient(transport=transport_class(DnsPool.USER_URL)) as client:
        with pytest.raises(library.DecodingError):
            await client.get("https://example.com/")
    assert stream.closed
@pytest.mark.anyio
@pytest.mark.parametrize("encoding", ["UTF-8", "none", "binary", "aws-chunked", "identity", "", "identity, UTF-8"])
@pytest.mark.parametrize("library, transport_class", [
    (httpx, SSRFSafeTransport), (httpx, PersonalLlmTransport), (httpx2, SSRFSafeHttpx2Transport), (httpx2, PersonalLlmHttpx2Transport),
])
async def test_values_that_are_not_compression_formats_are_ignored_like_in_the_http_library(monkeypatch, public_dns, library, transport_class, encoding):
    async def send(self, request):
        return library.Response(200, headers={"Content-Encoding": encoding}, stream=RecordedStream(b"hello"))
    monkeypatch.setattr(library.AsyncHTTPTransport, "handle_async_request", send)
    async with library.AsyncClient(transport=transport_class(DnsPool.USER_URL)) as client:
        ours = (await client.get("https://example.com/")).content
    assert ours == library.Response(200, headers={"Content-Encoding": encoding}, content=b"hello").content == b"hello"
@pytest.mark.anyio
async def test_a_compression_format_next_to_other_values_is_still_expanded(upstream, public_dns):
    body = compressed(b"hello", 31)
    upstream["handler"] = lambda request: httpx.Response(200, headers={"Content-Encoding": "UTF-8, gzip"}, stream=RecordedStream(body))
    async with httpx.AsyncClient(transport=SSRFSafeTransport(DnsPool.USER_URL)) as client:
        assert (await client.get("https://example.com/")).content == b"hello"
@pytest.mark.anyio
@pytest.mark.parametrize("configured, sent", [("identity", "identity"), (" Identity ", " Identity "), ("br", "gzip, deflate"), ("gzip", "gzip, deflate")])
@pytest.mark.parametrize("library, transport_class", [(httpx, SSRFSafeTransport), (httpx2, SSRFSafeHttpx2Transport)])
async def test_callers_can_ask_for_uncompressed_responses(monkeypatch, public_dns, library, transport_class, configured, sent):
    received = []
    async def send(self, request):
        received.append(request.headers["Accept-Encoding"])
        return library.Response(200, content=b"ok")
    monkeypatch.setattr(library.AsyncHTTPTransport, "handle_async_request", send)
    async with library.AsyncClient(transport=transport_class(DnsPool.USER_URL)) as client:
        await client.get("https://example.com/", headers={"Accept-Encoding": configured})
    assert received == [sent]
@pytest.mark.anyio
async def test_the_obsolete_second_cookie_header_is_dropped(upstream, public_dns):
    upstream["handler"] = lambda request: httpx.Response(200, headers=[("Set-Cookie", "a=1"), ("Set-Cookie2", "b=2; Version=1"), ("set-cookie2", "c=3")])
    async with httpx.AsyncClient(transport=SSRFSafeTransport(DnsPool.USER_URL)) as client:
        response = await client.get("https://example.com/")
        assert "Set-Cookie2" not in response.headers
        assert dict(client.cookies) == {"a": "1"}
@pytest.mark.anyio
async def test_damaged_compressed_content_is_a_decoding_error(upstream, public_dns):
    upstream["handler"] = lambda request: httpx.Response(200, headers={"Content-Encoding": "gzip"}, stream=RecordedStream(b"not gzip"))
    async with httpx.AsyncClient(transport=SSRFSafeTransport(DnsPool.USER_URL)) as client:
        with pytest.raises(httpx.DecodingError):
            await client.get("https://example.com/")
@pytest.mark.anyio
@pytest.mark.parametrize("charset, used", [
    ("big5", "big5"), ("GB18030", "gb18030"), ("ISO-8859-1", "iso8859-1"), ("windows-1252", "cp1252"), ("Shift_JIS", "shift_jis"), ("UTF-16", "utf-16"),
    ("punycode", "utf-8"), ("idna", "utf-8"), ("utf-7", "utf-8"), ("unicode_escape", "utf-8"), ("zlib", "utf-8"), ("bz2", "utf-8"), ("no-such-charset", "utf-8"),
    ('"Big5"', "big5"), ("big5; boundary=x", "big5"), ("utf-16; charset=big5", "utf-16"), ("", "utf-8"), ("x" * 300, "utf-8"),
])
async def test_only_common_text_encodings_are_used_for_decoding(upstream, public_dns, charset, used):
    upstream["handler"] = lambda request: httpx.Response(200, headers={"Content-Type": f"text/html; charset={charset}"}, stream=RecordedStream(b"abc"))
    async with httpx.AsyncClient(transport=SSRFSafeTransport(DnsPool.USER_URL)) as client:
        assert (await client.get("https://example.com/")).encoding == used
async def used_encoding(content_type):
    received = httpx.Response(200, headers={"Content-Type": content_type}, stream=RecordedStream(b""))
    return (await ssrf_protection._bounded_response(received, "gzip, deflate", httpx.DecodingError)).encoding
@pytest.mark.anyio
@pytest.mark.parametrize("label", [
    "utf8", "UTF_8", "us-ascii", "latin1", "ISO_8859-1:1987", "iso-8859-15", "cp1250", "windows-1258", "big5-hkscs", "ms950", "GB_2312-80", "x-gbk",
    "euc-jp", "ISO-2022-JP", "ms932", "ks_c_5601-1987", "KOI8-U", "TIS-620", "utf-16le", "UTF-8-SIG", "hz-gb-2312", "ISO-8859-12",
])
async def test_encoding_labels_mean_the_same_as_in_python(label):
    try:
        expected = codecs.lookup(label).name
    except LookupError:
        expected = "utf-8"
    assert await used_encoding(f"text/html; charset={label}") == expected
@pytest.mark.anyio
async def test_only_a_plain_charset_parameter_is_used():
    assert await used_encoding("text/html;charset = 'big5'") == "big5"
    for content_type in ("text/html", "", "text/html; charset*=punycode''big5-", "text/html; mycharset=big5", "text/html; " + "a=b; " * 100 + "charset=big5"):
        assert await used_encoding(content_type) == "utf-8", content_type
@pytest.mark.anyio
async def test_encoding_names_from_servers_are_not_remembered(upstream, public_dns):
    before = set(encodings._cache)
    async with httpx.AsyncClient(transport=SSRFSafeTransport(DnsPool.USER_URL)) as client:
        for number in range(3):
            upstream["handler"] = lambda request: httpx.Response(200, headers={"Content-Type": f"text/html; charset=no-such-name-{number}"}, content=b"a")
            assert (await client.get("https://example.com/")).text == "a"
    assert set(encodings._cache) == before
@pytest.mark.anyio
async def test_a_long_content_type_is_read_in_linear_time(upstream, public_dns):
    async def seconds(length):
        upstream["handler"] = lambda request: httpx.Response(200, headers={"Content-Type": 'text/html; x="' + ";" * length}, content=b"a")
        timings = []
        async with httpx.AsyncClient(transport=SSRFSafeTransport(DnsPool.USER_URL)) as client:
            for _ in range(3):
                started = time.perf_counter()
                assert (await client.get("https://example.com/")).text == "a"
                timings.append(time.perf_counter() - started)
        return min(timings)
    assert await seconds(16_000) < 30 * await seconds(1_000)
@pytest.mark.anyio
async def test_pages_in_a_local_encoding_are_still_read_correctly(upstream, public_dns):
    upstream["handler"] = lambda request: httpx.Response(200, headers={"Content-Type": "text/html; charset=big5"}, stream=RecordedStream("資訊安全".encode("big5")))
    assert await safe_fetch_text("https://example.com/", DnsPool.USER_URL) == "資訊安全"
def parse_seconds(received):
    timings = []
    for _ in range(3):
        connection = h11.Connection(our_role=h11.CLIENT)
        connection.send(h11.Request(method="GET", target="/", headers=[("Host", "example.com")]))
        connection.send(h11.EndOfMessage())
        connection.receive_data(received)
        started = time.perf_counter()
        with pytest.raises(h11.RemoteProtocolError):
            while True:
                connection.next_event()
        timings.append(time.perf_counter() - started)
    return min(timings)
@pytest.mark.parametrize("before, after", [
    (b"HTTP/1.1 200 OK\r\nx:", b"\0\r\n\r\n"),
    (b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n1;", b"\nx\r\n"),
])
def test_long_whitespace_in_http_framing_is_rejected_in_linear_time(before, after):
    assert parse_seconds(before + b" " * 8_000 + after) < 30 * parse_seconds(before + b" " * 1_000 + after)
@pytest.mark.parametrize("current, original, lines", [
    (h11._readers.header_field_re, h11._abnf.header_field, [
        b"Content-Type: text/html", b"x:", b"x: ", b"x:\t a  b \t", b"x:a", b"x: a\0", b"x: \0", b"x : a", b": a", b"x", b"", b"x: a\x0bb", b"Set-Cookie: a=b; Path=/", b"x:\xe4\xb8\xad", b"x: a:b",
    ]),
    (h11._readers.chunk_header_re, h11._abnf.chunk_header, [
        b"0\r\n", b"1a\r\n", b"1A  \t\r\n", b"5;name=value\r\n", b"5; name \r\n", b"5;\r\n", b"5 ;a\r\n", b"g\r\n", b"\r\n", b"5", b"5;a\nb\r\n", b"5 x\r\n", b"123456789012345678901\r\n",
    ]),
])
def test_http_framing_accepts_the_same_lines_as_before(current, original, lines):
    def groups(pattern, line):
        match = pattern.fullmatch(line)
        return match and match.groupdict()
    for line in lines:
        assert groups(current, line) == groups(re.compile(original.encode("ascii")), line), line
@pytest.mark.anyio
@pytest.mark.parametrize("core, library, transport_class", [(httpcore, httpx, SSRFSafeTransport), (httpcore2, httpx2, SSRFSafeHttpx2Transport)])
async def test_hosts_that_share_an_address_do_not_share_a_connection(public_dns, core, library, transport_class):
    verified = []
    class Stream(core.AsyncMockStream):
        async def start_tls(self, ssl_context, server_hostname=None, timeout=None):
            verified.append(server_hostname)
            return self
    class Backend(core.AsyncMockBackend):
        async def connect_tcp(self, *args, **kwargs):
            return Stream([b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nok"] * 2)
    transport = transport_class(DnsPool.USER_URL)
    transport._transport._pool._network_backend = Backend([])
    async with library.AsyncClient(transport=transport) as client:
        for host in ("first.example.com", "second.example.com"):
            assert (await client.get(f"https://{host}/")).text == "ok"
    assert verified == ["first.example.com", "second.example.com"]
@pytest.mark.anyio
@pytest.mark.parametrize("headers, chunks, size, pauses", [
    ({}, [b"a"] * 2_000, 2_000, 2_000 // MAX_CHUNKS_WITHOUT_PAUSE),
    ({"Content-Encoding": "gzip"}, [compressed(b"a" * 16 * MAX_INFLATED_CHUNK_BYTES, 31)], 16 * MAX_INFLATED_CHUNK_BYTES, 16),
])
async def test_reading_a_response_lets_other_work_run(upstream, public_dns, headers, chunks, size, pauses):
    upstream["handler"] = lambda request: httpx.Response(200, headers=headers, stream=RecordedStream(*chunks))
    turns = 0
    async def other_work():
        nonlocal turns
        while True:
            turns += 1
            await asyncio.sleep(0)
    other = asyncio.create_task(other_work())
    async with httpx.AsyncClient(transport=SSRFSafeTransport(DnsPool.USER_URL)) as client:
        assert (await client.get("https://example.com/")).content == b"a" * size
    other.cancel()
    assert turns >= pauses
@pytest.mark.anyio
async def test_reading_a_page_has_a_total_time_limit(monkeypatch, upstream, public_dns):
    monkeypatch.setattr(ssrf_protection, "MAX_OUTBOUND_FETCH_SECONDS", 0.2)
    class SlowStream(RecordedStream):
        async def __aiter__(self):
            for chunk in self.chunks:
                await asyncio.sleep(0.05)
                yield chunk
    stream = SlowStream(*[b"a"] * 20)
    upstream["handler"] = lambda request: httpx.Response(200, stream=stream)
    with pytest.raises(ValueError, match="已中斷"):
        await safe_fetch_text("https://example.com/", DnsPool.USER_URL)
    assert stream.closed
@pytest.mark.anyio
async def test_slow_lookups_of_one_user_leave_room_for_other_users(monkeypatch):
    monkeypatch.setattr(ssrf_protection, "DNS_RESOLVE_TIMEOUT_SECONDS", 0.5)
    answered = threading.Event()
    running = []
    def resolve(hostname, port):
        if hostname.startswith("slow"):
            running.append(hostname)
            answered.wait(10)
        return [ipaddress.ip_address("93.184.216.34")]
    monkeypatch.setattr(ssrf_protection, "_resolve_hostname_sync", resolve)
    async def lookup(user_id, hostname, dns_pool):
        begin_request("test-request")
        bind_request_user(user_id)
        return await ssrf_protection.resolve_hostname(hostname, 443, dns_pool)
    def lookup_as(user_id, hostname, dns_pool=DnsPool.USER_URL):
        return asyncio.create_task(lookup(user_id, hostname, dns_pool))
    try:
        slow = [lookup_as(1, f"slow{number}.example.com") for number in range(40)]
        await asyncio.sleep(0.05)
        assert await lookup_as(2, "fast.example.com") != []
        assert await asyncio.gather(*slow) == [[]] * 40
        assert len(running) == MAX_DNS_LOOKUPS_PER_USER
        assert await lookup_as(1, "fast.example.com") == []
        assert await lookup_as(1, "model.example.com", DnsPool.PERSONAL_LLM) != []
        running.clear()
        slow = [lookup_as(1, f"slow{number}.example.com", DnsPool.PERSONAL_LLM) for number in range(10)]
        assert await asyncio.gather(*slow) == [[]] * 10
        assert len(running) == MAX_DNS_LOOKUPS_PER_USER
    finally:
        answered.set()
    assert await lookup_as(1, "fast.example.com") != []