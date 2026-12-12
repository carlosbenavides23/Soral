"""Bounded scheduling of independent single-URL acquisitions."""
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from queue import Empty, Full, Queue
import signal
from threading import Event, Thread, current_thread, main_thread

from .acquisition import AcquisitionRequest, AcquisitionResult


def run_batch(
    requests: Iterable[AcquisitionRequest],
    acquire: Callable[[AcquisitionRequest], AcquisitionResult],
    emit: Callable[[AcquisitionResult], None],
    finish_output: Callable[[], None],
    concurrency: int,
    cancel: Event,
) -> int:
    # One unread target can wait while results are delivered, even if stdin stalls.
    incoming: Queue[AcquisitionRequest | Exception | None] = Queue(maxsize=1)
    # Only the main thread submits work, with at most concurrency items outstanding.
    completed: Queue[AcquisitionResult | BaseException | None] = Queue(maxsize=concurrency)
    wake = Event()
    interrupted = False

    def interrupt(_signum, _frame):
        nonlocal interrupted
        interrupted = True

    def publish(item):
        while not cancel.is_set() and not interrupted:
            try:
                incoming.put(item, timeout=0.05)
            except Full:
                continue
            wake.set()
            return

    def feed():
        try:
            for request in requests:
                if cancel.is_set() or interrupted:
                    return
                publish(request)
        except Exception as exc:
            publish(exc)
        else:
            publish(None)

    def perform(request):
        try:
            result = None if cancel.is_set() or interrupted else acquire(request)
        except BaseException as exc:
            completed.put_nowait(exc)
        else:
            completed.put_nowait(result)
        finally:
            wake.set()

    previous_handler = None
    if current_thread() is main_thread():
        previous_handler = signal.signal(signal.SIGINT, interrupt)
    active = 0
    source_done = False
    input_error = None
    outcomes: set[int] = set()
    reader = Thread(target=feed, name="soral-input", daemon=True)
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
                        result = completed.get_nowait()
                    except Empty:
                        pass
                    else:
                        active -= 1
                        if isinstance(result, BaseException):
                            raise result
                        if result is not None:
                            emit(result)
                            outcomes.add(result.exit_code)
                        continue
                    if not source_done and active < concurrency:
                        try:
                            request = incoming.get_nowait()
                        except Empty:
                            pass
                        else:
                            if request is None or isinstance(request, Exception):
                                source_done = True
                                input_error = request
                            elif not interrupted:
                                active += 1
                                pool.submit(perform, request)
                            continue
                    if not source_done or active:
                        wake.wait(0.05)
            finally:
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
    if len(outcomes) == 1:
        return next(iter(outcomes))
    return 3
