"""Shared thread-pool fan-out/fan-in helper for the pipeline passes.

Workers must only make LLM calls and do pure/in-memory computation -- never touch a
TriageStore. TriageStore opens a single sqlite3 connection with the default
check_same_thread=True, so any store access from a pool thread raises
ProgrammingError. on_result()/on_failure() run back on the calling thread as each
future resolves (via as_completed), which is where every store write belongs.

Using ThreadPoolExecutor even at max_workers=1 (rather than a separate inline-loop
branch) is deliberate: a single worker thread still executes submitted tasks strictly
one at a time in submission order, so completion order equals submission order --
exactly what order-sensitive callers (and the offline test suite's scripted
FakeClient) need when they pin max_concurrency=1.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Callable, TypeVar

from triage.llm.client import LLMCallFailure

T = TypeVar("T")
R = TypeVar("R")


def run_concurrent(
    items: list[T],
    worker_fn: Callable[[T], R],
    *,
    max_workers: int,
    on_result: Callable[[T, R], None],
    on_failure: Callable[[T, LLMCallFailure], None],
) -> None:
    """Runs worker_fn(item) for each item across a thread pool of size max_workers.
    As each one finishes, calls on_result(item, result) on the calling thread, or
    on_failure(item, exc) if worker_fn raised LLMCallFailure -- mirroring each pass's
    existing per-document try/except so one bad document doesn't abort the run. Any
    other exception propagates and aborts the run, same as today's plain loop."""
    if not items:
        return

    with ThreadPoolExecutor(max_workers=max(1, max_workers)) as pool:
        futures = {pool.submit(worker_fn, item): item for item in items}
        for future in as_completed(futures):
            item = futures[future]
            try:
                result = future.result()
            except LLMCallFailure as exc:
                on_failure(item, exc)
                continue
            on_result(item, result)
