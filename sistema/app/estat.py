"""Estatística descritiva usada em todos os benchmarks."""
import statistics


def resumo(v):
    v = sorted(v)
    n = len(v)
    pct = lambda p: v[min(n - 1, round(p / 100 * (n - 1)))]
    return {"n": n, "media": statistics.fmean(v), "dp": statistics.stdev(v) if n > 1 else 0.0,
            "p50": pct(50), "p95": pct(95), "p99": pct(99), "min": v[0], "max": v[-1]}
