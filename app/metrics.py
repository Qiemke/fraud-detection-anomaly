from collections import Counter, defaultdict, deque

import numpy as np

from app.schemas import RequestStats, ResponseTime, Stats

TIMING_WINDOW = 10_000


class Measurements:
    def __init__(self) -> None:
        self.statuses: Counter[int] = Counter()
        self.times_ms: deque[float] = deque(maxlen=TIMING_WINDOW)

    def record(self, status: int, elapsed_ms: float) -> None:
        self.statuses[status] += 1
        self.times_ms.append(elapsed_ms)

    def summary(self) -> RequestStats:
        timing = None
        if self.times_ms:
            p50, p95, p99 = np.percentile(self.times_ms, [50, 95, 99])
            timing = ResponseTime(p50=p50, p95=p95, p99=p99)
        return RequestStats(
            total_requests=self.statuses.total(),
            by_status=dict(self.statuses),
            response_time_ms=timing,
        )


class Metrics:
    def __init__(self) -> None:
        self.overall = Measurements()
        self.routes: defaultdict[str, Measurements] = defaultdict(Measurements)

    def record(self, route: str, status: int, elapsed_ms: float) -> None:
        self.overall.record(status, elapsed_ms)
        self.routes[route].record(status, elapsed_ms)

    def snapshot(self) -> Stats:
        return Stats(
            overall=self.overall.summary(),
            routes={route: data.summary() for route, data in self.routes.items()},
        )
