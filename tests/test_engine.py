"""Tests for the concurrent engine."""

import time

from mapquery.engine import run_many
from mapquery.models import ProviderStatus


def _slow(value: str, delay: float) -> str:
    """Sleep for a while, then return a value."""
    time.sleep(delay)
    return value


def test_results_keep_the_input_order() -> None:
    """The result order follows the input order, not the finish order."""
    tasks = {
        "baidu": lambda: _slow("baidu", 0.05),
        "amap": lambda: _slow("amap", 0.01),
        "tencent": lambda: _slow("tencent", 0.03),
    }
    results = run_many(tasks, jobs=3)

    assert list(results.keys()) == ["baidu", "amap", "tencent"]
    assert results["baidu"].data == "baidu"
    assert results["amap"].data == "amap"
    assert results["tencent"].data == "tencent"


def test_one_failure_does_not_break_the_others() -> None:
    """A broken task only breaks its own result."""
    def broken() -> str:
        raise ValueError("this task is broken")

    tasks = {"baidu": broken, "amap": lambda: "amap", "tencent": lambda: "tencent"}
    results = run_many(tasks, jobs=3)

    assert results["baidu"].status == ProviderStatus.ERROR
    assert results["baidu"].error is not None
    assert "broken" in results["baidu"].error
    assert results["amap"].status == ProviderStatus.OK
    assert results["amap"].data == "amap"
    assert results["tencent"].status == ProviderStatus.OK


def test_a_timeout_becomes_the_timeout_status() -> None:
    """A timeout error is reported as a timeout, not as a plain error."""
    def too_slow() -> str:
        raise TimeoutError("the request timed out")

    results = run_many({"baidu": too_slow}, jobs=1)

    assert results["baidu"].status == ProviderStatus.TIMEOUT
    assert results["baidu"].data is None


def test_every_result_has_a_time_and_a_count() -> None:
    """Each result carries the elapsed time and the attempt count."""
    results = run_many({"baidu": lambda: "ok"}, jobs=1)

    result = results["baidu"]
    assert result.status == ProviderStatus.OK
    assert result.attempts == 1
    assert result.elapsed_ms >= 0


def test_an_empty_task_list_gives_an_empty_result() -> None:
    """Nothing to do means nothing to return."""
    assert run_many({}, jobs=4) == {}
