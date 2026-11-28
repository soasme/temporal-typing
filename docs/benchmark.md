# Benchmark

How long the front-end takes to read declarations, measured by
`make bench` (`bench/frontend.py`): each case is the best of several runs.
`make bench-check` fails when a case is more than 25% slower than this
report.

Measured with Python 3.14.2 on Darwin arm64.

| Case | What is read | Time |
|---|---|---|
| `examples` | examples/: 7 files, 11 models | 11.5 ms |
| `big` | one specification: 40 variables, 200 actions (1692 lines) | 54.2 ms |
| `many` | 211 files of examples copied 30 times | 407.0 ms |
| `import` | python -c 'import temporal_typing' | 52.6 ms |
| `import-frontend` | python -c 'import temporal_typing.frontend' | 64.1 ms |
