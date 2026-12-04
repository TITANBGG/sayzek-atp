import logging
logging.basicConfig(level=logging.INFO, format="%(message)s")
log = logging.getLogger(__name__)
import sqlite3, struct, time, random
import sqlite_vec
c = sqlite3.connect(":memory:")
c.enable_load_extension(True); sqlite_vec.load(c); c.enable_load_extension(False)
log.info("sqlite_vec %s", c.execute("select vec_version()").fetchone()[0])
d = 4096
c.execute(f"create virtual table v using vec0(scope text partition key, embedding float[{d}] distance_metric=cosine)")
random.seed(0)
rows = [("t1" if i % 2 else "t2", struct.pack(f"{d}f", *[random.random() for _ in range(d)])) for i in range(2000)]
c.executemany("insert into v(scope, embedding) values (?, ?)", rows)
q = rows[11][1]
ts=[]
for _ in range(50):
    t=time.perf_counter(); r=c.execute("select rowid, distance from v where embedding match ? and scope='t1' and k=1", (q,)).fetchall(); ts.append((time.perf_counter()-t)*1000)
ts.sort(); log.info("sqlite-vec n=1000/scope d=4096 p50=%.2fms p95=%.2fms %s", ts[25], ts[47], r)
