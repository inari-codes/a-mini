import asyncio
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import pytest

from amini import run, run_async
from amini.capabilities import Capabilities
from amini.errors import MiniRuntimeError


def test_text_and_collection_builtins():
    output = []
    run(
        """set parts to split(trim("  A, b, A  "), ", ")
set normalized to join([upper(parts[0]), lower(parts[1])], "-")
set updated to append([3, 1, 2], 4)
say [normalized, replace("one one", "one", "two", 1)]
say [length(updated), contains(updated, 4), sort(updated), reverse(updated)]
say [keys({"x": 1, "y": 2}), values({"x": 1, "y": 2}), unique([1, 1, true, 2])]
say [get({"x": 1}, "missing", 9), has_key({"x": 1}, "x"), merge({"x": 1}, {"x": 2, "y": 3}), remove({"x": 1, "y": 2}, "x")]
say range(2, 8, 2)
""",
        output=output.append,
    )
    assert output == [
        ["A-b", "two one"],
        [4, True, [1, 2, 3, 4], [4, 2, 1, 3]],
        [["x", "y"], [1, 2], [1, 2]],
        [9, True, {"x": 2, "y": 3}, {"y": 2}],
        [2, 4, 6],
    ]


def test_text_and_collection_builtin_validation_and_limits():
    with pytest.raises(MiniRuntimeError, match="strings"):
        run('say join(["ok", 1], ",")', output=lambda _: None)
    with pytest.raises(MiniRuntimeError, match="zero"):
        run("say range(0, 10, 0)", output=lambda _: None)
    with pytest.raises(MiniRuntimeError, match="Collection item limit"):
        run("say range(10)", output=lambda _: None, max_collection_items=3)
    with pytest.raises(MiniRuntimeError, match="String size limit"):
        run('say upper("four")', output=lambda _: None, max_string_bytes=3)
    with pytest.raises(MiniRuntimeError, match="String size limit"):
        run(
            'say replace("abcd", "", "1234567")',
            output=lambda _: None,
            max_string_bytes=8,
        )


def test_application_conversion_utc_and_environment_helpers(monkeypatch):
    monkeypatch.setenv("APP_MODE", "test")
    output = []
    run(
        'say [parse_int(" 42 "), parse_float("3.5"), to_string(null), utc_now(), env("APP_MODE"), env("MISSING", "fallback")]',
        output=output.append,
        capabilities=Capabilities(environment_names=("APP_MODE", "MISSING")),
    )
    assert output[0][:3] == [42, 3.5, "None"]
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", output[0][3])
    assert output[0][4:] == ["test", "fallback"]
    with pytest.raises(MiniRuntimeError, match="not permitted"):
        run('say env("HOME")', output=lambda _: None)
    with pytest.raises(MiniRuntimeError, match="Cannot parse"):
        run('say parse_int("abc")', output=lambda _: None)


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/redirect":
            self.send_response(302)
            self.send_header("Location", "http://example.com/")
            self.end_headers()
            return
        body = b"hello over http"
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.fixture
def local_http_server():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        thread.join(timeout=2)
        server.server_close()


def test_network_requires_explicit_host_capability():
    with pytest.raises(MiniRuntimeError, match="not permitted"):
        run('say http_get("http://example.com/")', output=lambda _: None)


def test_capability_gated_http_get_post_and_response_limit(local_http_server):
    capabilities = Capabilities(
        network_hosts=("127.0.0.1",), max_network_response_bytes=64
    )
    output = []
    run(
        f'say [http_get("{local_http_server}/"), http_post("{local_http_server}/", "posted")]',
        output=output.append,
        capabilities=capabilities,
    )
    assert output == [["hello over http", "posted"]]
    with pytest.raises(MiniRuntimeError, match="not permitted"):
        run(
            f'say http_get("{local_http_server}/")',
            output=lambda _: None,
            capabilities=Capabilities(network_hosts=("127.0.0.2",)),
        )
    with pytest.raises(MiniRuntimeError, match="response exceeds"):
        run(
            f'say http_get("{local_http_server}/")',
            output=lambda _: None,
            capabilities=Capabilities(
                network_hosts=("127.0.0.1",), max_network_response_bytes=3
            ),
        )
    with pytest.raises(MiniRuntimeError, match="HTTP request failed"):
        run(
            f'say http_get("{local_http_server}/redirect")',
            output=lambda _: None,
            capabilities=capabilities,
        )


def test_async_http_await_does_not_block_event_loop(local_http_server):
    async def exercise():
        output = []
        await run_async(
            f'say await http_get("{local_http_server}/")',
            output=output.append,
            capabilities=Capabilities(network_hosts=("127.0.0.1",)),
        )
        return output

    assert asyncio.run(exercise()) == ["hello over http"]


def test_slice_strings_and_lists():
    from amini import run

    output = []
    run('say slice("hello", 1, 4)\nsay slice([1, 2, 3], 0, 2)', output=output.append)
    assert output == ["ell", [1, 2]]
