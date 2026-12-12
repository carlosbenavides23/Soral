"""Bounded scheduling of independent single-URL acquisitions."""
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from queue import Empty, Full, Queue
import signal
from threading import Event, Lock, Thread, current_thread, main_thread

from .acquisition import AcquisitionRequest, AcquisitionResult


def run_batch(
    requests: Iterable[AcquisitionRequest],
    acquire: Callable[[AcquisitionRequest], AcquisitionResult],
    emit: Callable[[AcquisitionResult], None],
    finish_output: Callable[[], None],
    concurrency: int,
    cancel: Event,
    *,
    process: Callable[[AcquisitionRequest, int, AcquisitionResult, Callable[[], None]], int] | None = None,
) -> int:
    # One unread target can wait while results are delivered, even if stdin stalls.
    incoming: Queue[tuple[int, AcquisitionRequest]] = Queue(maxsize=1)
    # Only the main thread submits work, with at most concurrency items outstanding.
    completed: Queue[tuple[int, AcquisitionRequest, AcquisitionResult | BaseException | None]] = Queue(maxsize=concurrency)
    wake = Event()
    interrupted = False
    input_error = None
    input_lock = Lock()
    producer_done = Event()
    stop_input = Event()
    budget_stopped = False

    def interrupt(_signum, _frame):
        nonlocal interrupted
        interrupted = True

    def publish(item):
        while not stop_input.is_set() and not cancel.is_set() and not interrupted:
            try:
                incoming.put(item, timeout=0.05)
            except Full:
                continue
            wake.set()
            return

    def feed():
        nonlocal input_error
        try:
            for index, request in enumerate(requests):
                if stop_input.is_set() or cancel.is_set() or interrupted:
                    return
                publish((index, request))
                if stop_input.is_set():
                    return
        except Exception as exc:
            with input_lock:
                if not stop_input.is_set():
                    input_error = exc
        finally:
            producer_done.set()
            wake.set()

    def perform(index, request):
        try:
            result = None if cancel.is_set() or interrupted else acquire(request)
        except BaseException as exc:
            result = exc
        completed.put_nowait((index, request, result))
        wake.set()

    previous_handler = None
    if current_thread() is main_thread():
        previous_handler = signal.signal(signal.SIGINT, interrupt)
    active = 0
    source_done = False
    outcomes: set[int] = set()
    reader = Thread(target=feed, name="soral-input", daemon=True)

    def stop_scheduling():
        nonlocal source_done, budget_stopped
        with input_lock:
            if not source_done:
                budget_stopped = not (producer_done.is_set() and incoming.empty())
                source_done = True
                stop_input.set()

    try:
        with ThreadPoolExecutor(max_workers=concurrency, thread_name_prefix="soral-fetch") as pool:
            reader.start()
            try:
                while not source_done or active:
                    wake.clear()
                    if interrupted:
                        source_done = True
                        cancel.set()
                    try:
                        index, target, result = completed.get_nowait()
                    except Empty:
                        pass
                    else:
                        active -= 1
                        if isinstance(result, BaseException):
                            raise result
                        if result is not None:
                            if process is None:
                                emit(result)
                                outcomes.add(result.exit_code)
                            else:
                                outcomes.add(process(target, index, result, stop_scheduling))
                            # Do not keep an emitted acquisition alive while awaiting input.
                            del result, target
                        continue
                    if not source_done and active < concurrency:
                        try:
                            index, request = incoming.get_nowait()
                        except Empty:
                            if producer_done.is_set() and incoming.empty():
                                source_done = True
                        else:
                            if not interrupted:
                                active += 1
                                pool.submit(perform, index, request)
                            continue
                    if not source_done or active:
                        wake.wait(0.05)
            finally:
                stop_input.set()
                cancel.set()
    finally:
        try:
            finish_output()
        finally:
            if previous_handler is not None:
                signal.signal(signal.SIGINT, previous_handler)
    if interrupted:
        return 130
    if input_error is not None:
        raise input_error
    if not outcomes:
        return 2
    if budget_stopped and 0 in outcomes:
        return 3
    if len(outcomes) == 1:
        return next(iter(outcomes))
    return 3
