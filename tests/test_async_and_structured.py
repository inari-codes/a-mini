import asyncio

import pytest

from amini import run, run_async, run_file_async
from amini.capabilities import Capabilities
from amini.errors import MiniRuntimeError
from amini.parser import parse_program


def test_json_round_trip_in_sync_runtime():
    output = []
    run(
        'set value to {"items": [1, true, null], "name": "mini"}\n'
        "say json_decode(json_encode(value))\n",
        output=output.append,
    )
    assert output == [{"items": [1, True, None], "name": "mini"}]


def test_json_rejects_invalid_json_and_non_string_map_keys():
    with pytest.raises(MiniRuntimeError, match="JSON map keys"):
        run("say json_encode({1: 2})", output=lambda _: None)
    with pytest.raises(MiniRuntimeError, match="Cannot decode JSON"):
        run('say json_decode("not json")', output=lambda _: None)


def test_sync_runtime_rejects_async_calls():
    source = "async function work()\n    return 1\nend\nsay work()\n"
    with pytest.raises(MiniRuntimeError, match="requires run_async"):
        run(source, output=lambda _: None)


def test_parser_accepts_async_await_spawn_and_null():
    program = parse_program(
        "async function work()\n    return null\nend\n"
        "set result to spawn work()\n"
        "say await work()\n"
    )
    assert program.statements[0].is_async is True


def test_async_functions_tasks_and_events_are_cooperative():
    source = """async function worker(value)
    await sleep(0.001)
    emit("finished", value)
    return value + 1
end
set first_task to spawn worker(1)
set second_task to spawn worker(4)
set first_event to await receive("finished")
set first_result to await first_task
set second_result to await second_task
say [first_event, first_result, second_result]
"""
    output = []
    asyncio.run(run_async(source, output=output.append))
    assert output == [[1, 2, 5]]


def test_async_task_limit_and_receive_timeout():
    source = """async function pause()
    await sleep(0.01)
end
set first to spawn pause()
set second to spawn pause()
"""
    with pytest.raises(MiniRuntimeError, match="task limit"):
        asyncio.run(run_async(source, output=lambda _: None, max_async_tasks=1))
    with pytest.raises(MiniRuntimeError, match="timed out"):
        asyncio.run(
            run_async(
                'set result to await receive("missing")',
                output=lambda _: None,
                max_async_wait_seconds=0.01,
            )
        )


def test_async_module_import_uses_read_capabilities(tmp_path):
    module = tmp_path / "worker.mini"
    module.write_text("async function work()\n    return 7\nend\n", encoding="utf-8")
    program = tmp_path / "main.mini"
    program.write_text(
        'import "worker.mini" as worker\nset result to await worker.work()\nsay result\n',
        encoding="utf-8",
    )
    output = []
    asyncio.run(
        run_file_async(
            program,
            output=output.append,
            capabilities=Capabilities(read_roots=(tmp_path,)),
        )
    )
    assert output == [7]


def test_awaited_task_failure_can_be_caught_once():
    source = """async function fail()
    throw "task failure"
end
set task to spawn fail()
try
    await task
catch problem
    say problem
end
"""
    output = []
    asyncio.run(run_async(source, output=output.append))
    assert len(output) == 1
    assert "task failure" in output[0]


def test_async_cli_example_is_not_required_for_sync_entry_point():
    with pytest.raises(MiniRuntimeError, match="run_async"):
        run("say await sleep(0.001)", output=lambda _: None)
