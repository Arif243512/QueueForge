
## Performance Benchmarks

QueueForge was benchmarked using 100 background jobs,
each simulating a 50 ms I/O-bound operation.

Each worker configuration was evaluated across three
repetitions, with the median execution-time run reported.

### Results

| Workers | Time (s) | Jobs/sec | P50 (ms) | P95 (ms) | Speedup | Efficiency |
|--------:|---------:|---------:|---------:|---------:|--------:|-----------:|
| 1 | 6.682 | 14.97 | 3763.27 | 6385.38 | 1.00x | 100.00% |
| 2 | 3.350 | 29.85 | 2058.51 | 3229.60 | 1.99x | 99.73% |
| 4 | 2.300 | 43.49 | 1460.21 | 2225.72 | 2.91x | 72.64% |
| 8 | 1.729 | 57.83 | 1235.82 | 1661.38 | 3.86x | 48.30% |

### Key Findings

- Achieved a maximum measured speedup of 3.86x.
- Increased throughput from 14.97 to 57.83 jobs/sec.
- Reduced total execution time by approximately 74.1%.
- Achieved 99.73% scaling efficiency with two workers.
- Completed all 100 jobs in every reported configuration.
- Reduced P95 job latency by approximately 74.0%.

### Scaling Analysis

Performance improves as additional workers are introduced,
but scaling efficiency decreases at higher worker counts.

Potential contributing factors include SQLite's serialized
write transactions, database contention, thread scheduling,
and synchronization overhead.

These results demonstrate the benefits and limitations of
concurrent background job processing using a single-host
SQLite storage architecture.

The benchmark represents a simulated I/O-bound workload
and should not be interpreted as a CPU-bound performance
guarantee.

Reported latency includes time spent waiting in the queue.

### Reproduce the Benchmark

```bash
python -m benchmarks.worker_benchmark --jobs 100 --duration 0.05 --repeats 3
```

Raw benchmark results are available in
[benchmarks/results.csv](benchmarks/results.csv).

## Dashboard

![QueueForge Dashboard](docs_dashboard.png)