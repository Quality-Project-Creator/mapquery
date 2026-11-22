"""The concurrent engine.

Every provider is called in its own thread. One provider failing never
stops the others, and the results always come back in the input order.
"""

import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable, Dict

import requests

from .http import RateLimitError
from .models import Channel, ProviderError, ProviderResult, ProviderStatus

# A named job. The name is the provider name.
TaskMap = Dict[str, Callable[[], Any]]


def status_for_error(exc: BaseException) -> ProviderStatus:
    """Return the status that matches an exception."""
    if isinstance(exc, (requests.Timeout, TimeoutError)):
        return ProviderStatus.TIMEOUT
    if isinstance(exc, RateLimitError):
        return ProviderStatus.RATE_LIMITED
    if isinstance(exc, ProviderError):
        return exc.status
    return ProviderStatus.ERROR


def _run_one(name: str, task: Callable[[], Any]) -> ProviderResult:
    """Run one task and turn the outcome into a ProviderResult."""
    started = time.monotonic()
    try:
        value = task()
    except Exception as exc:  # one failure must not stop the other providers
        elapsed_ms = int((time.monotonic() - started) * 1000)
        message = str(exc) or type(exc).__name__
        return ProviderResult(
            provider=name,
            status=status_for_error(exc),
            channel=Channel.DIRECT,
            data=None,
            error=message,
            elapsed_ms=elapsed_ms,
            attempts=1,
        )

    elapsed_ms = int((time.monotonic() - started) * 1000)

    if isinstance(value, ProviderResult):
        if not value.provider:
            value.provider = name
        if not value.elapsed_ms:
            value.elapsed_ms = elapsed_ms
        if not value.attempts:
            value.attempts = 1
        return value

    return ProviderResult(
        provider=name,
        status=ProviderStatus.OK,
        channel=Channel.DIRECT,
        data=value,
        elapsed_ms=elapsed_ms,
        attempts=1,
    )


def run_many(tasks: TaskMap, jobs: int = 8) -> Dict[str, ProviderResult]:
    """Run every task in a thread pool.

    The returned dict keeps the order of the input dict, never the order
    in which the tasks finished.
    """
    results: Dict[str, ProviderResult] = {}
    if not tasks:
        return results

    names = list(tasks.keys())
    workers = max(1, min(int(jobs), len(names)))

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {name: pool.submit(_run_one, name, tasks[name]) for name in names}
        for name in names:
            future = futures[name]
            try:
                results[name] = future.result()
            except Exception as exc:  # safety net, _run_one already catches errors
                results[name] = ProviderResult(
                    provider=name,
                    status=status_for_error(exc),
                    channel=Channel.DIRECT,
                    error=str(exc) or type(exc).__name__,
                )

    return results
