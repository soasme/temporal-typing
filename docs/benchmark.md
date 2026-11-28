# Benchmark

How long the front-end takes to read declarations, measured by
`make bench` (`bench/frontend.py`): each case is the best of several runs.
`make bench-check` fails when a case is more than 25% slower than this
report.

Measured with Python 3.14.2 on Darwin arm64.

| Case | What is read | Time |
|---|---|---|
| `examples` | examples/: 7 files, 11 models | 9.8 ms |
| `big` | one specification: 40 variables, 200 actions (1692 lines) | 42.1 ms |
| `many` | 211 files of examples copied 30 times | 317.4 ms |
| `import` | python -c 'import temporal_typing' | 38.8 ms |
| `import-frontend` | python -c 'import temporal_typing.frontend' | 48.6 ms |
