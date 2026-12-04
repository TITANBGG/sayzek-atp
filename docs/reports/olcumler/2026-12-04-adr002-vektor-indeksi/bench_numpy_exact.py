import logging
logging.basicConfig(level=logging.INFO, format="%(message)s")
log = logging.getLogger(__name__)
import sqlite3, sys, time
import numpy as np
log.info("python %s sqlite %s", sys.version.split()[0], sqlite3.sqlite_version)
rng = np.random.default_rng(0)
for d in (4096, 1024):
    for n in (1_000, 10_000, 50_000):
        m = rng.standard_normal((n, d), dtype=np.float32)
        m /= np.linalg.norm(m, axis=1, keepdims=True)
        q = m[7] + 0.01 * rng.standard_normal(d, dtype=np.float32)
        q /= np.linalg.norm(q)
        for _ in range(5):
            m @ q
        ts = []
        for _ in range(200):
            t = time.perf_counter(); s = m @ q; i = int(np.argmax(s)); ts.append((time.perf_counter() - t) * 1000)
        ts.sort()
        log.info("%s", f"numpy exact d={d} n={n:>6} mem={m.nbytes/2**20:7.1f}MiB p50={ts[100]:.3f}ms p95={ts[190]:.3f}ms top={i}")
