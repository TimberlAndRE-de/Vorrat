# Synthetic before/after performance evidence

Before source: exact Package B `0b4a7ccd178884564a6624f793b1303e414a6687`. After source: Package C implementation recorded in its Draft PR. Both use `measure.py`, the same pinned backend tool/runtime/dependencies, sequential runs, Docker CPU quota 2 and memory limit 1 GiB, Python 3.12.16/SQLite 3.53.4 on x86_64 WSL2. Twelve CPUs are visible inside the container despite the two-CPU quota. No production data, physical NAS, public network requests or live application files are involved.

Datasets: 100/1,000/5,000 batches, 20/200/1,000 products, 200/2,000/10,000 activity rows and the same number of retired notification states. Five positive-amount batches per product, fixed synthetic UUIDs, fixed date 2032-02-20, threshold 10, and the same expiry/notification transitions. `autoflush=False` matches production. The original immutable audit used Session's default autoflush and a smaller retired-state workload; its 20,006-query result is reference evidence, not this new controlled baseline. We do not conflate timings across those workloads.

Latency is instrumented with tracemalloc; limited-read time is the median of three, other workloads are single measured executions. Query calls and SQL parameter-set counts are both retained: batching removes round trips, not the underlying row work. Writer reservation duration is measured from the BEGIN IMMEDIATE dispatch through action completion on an uncontended synthetic database; it is not a physical NAS lock/wait distribution. Python peak allocations cover the measured operation; process peak RSS also includes fixture creation and earlier cases. Treat small latency differences as noise, not proven speedups.

| Workload at 5,000 batches | Before seconds | After seconds | Before SQL calls | After SQL calls |
|---|---:|---:|---:|---:|
| stock_limit_25 | 0.513309 | 0.010812 | 2 | 2 |
| stock_full | 0.905138 | 0.939341 | 2 | 2 |
| activity_page_30 | 0.005218 | 0.005179 | 1 | 1 |
| activity_product_page_30 | 0.003946 | 0.004740 | 1 | 1 |
| notifications_cold | 5.581977 | 3.617488 | 6007 | 8 |
| notifications_unchanged | 1.623999 | 1.605986 | 6 | 6 |
| notifications_horizon_changed | 10.862611 | 4.725577 | 10008 | 10 |

Limited reads load 5000 → 25 ORM stock objects; measured Python peak 13,668,226 → 145,883 bytes. Horizon-change writer reservation 10.862238 → 4.725222 seconds. Unchanged-feed query count remains six, and its peak allocations remain approximately 16 MB. Complete inventory reads still intentionally materialize complete inventory; their small timing regression is retained in the raw results rather than hidden.

Query plans change from a stock scan to the product-reference index, remove the lifetime-filtered activity temporary ORDER BY B-tree, and use multi-index OR for active/key notification state selection. At the largest dataset, the three new indexes occupy 835,584 bytes: {"ix_activity_product_lifetime_time": 622592, "ix_notification_states_active": 151552, "ix_stock_entries_product_id": 61440}. Total SQLite allocation after the workload is 11,517,952 → 12,357,632 bytes. This explicitly trades storage/write maintenance for bounded reference lookup and lifetime paging. No automatic history/media cleanup is introduced.

Reproduce in an isolated Linux backend environment: `python measure.py /absolute/output.json` with the chosen source/dependencies on PYTHONPATH. Before and after JSON retain all dataset sizes, latencies, calls/parameter sets, Python/RSS memory, writer timing, plans and allocation/index overhead. Actual Synology/Docker 20.10.3 performance remains part of REL-001.
