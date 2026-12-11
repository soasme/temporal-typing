# Benchmark

How long the front-end takes to read declarations, measured by
`make bench` (`bench/frontend.py`): each case is the best of several runs.
`make bench-check` fails when a case is more than 25% slower than this
report.

Measured with Python 3.14.2 on Darwin arm64.

| Case | What is read | Time |
|---|---|---|
| `examples` | examples/: 8 files, 12 models | 10.4 ms |
| `big` | one specification: 40 variables, 200 actions (1692 lines) | 43.7 ms |
| `many` | 241 files of examples copied 30 times | 343.9 ms |
| `import` | python -c 'import temporal_typing' | 45.5 ms |
| `import-frontend` | python -c 'import temporal_typing.frontend' | 55.6 ms |
