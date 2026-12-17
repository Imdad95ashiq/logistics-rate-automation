# Benchmark results

Measured on: Linux-6.18.44-fc-v2771-x86_64-with-glibc2.39, Python 3.13.18, 2 CPU cores.

| Rates per file | Rows read (both files) | Load + clean + compare | Excel report | Total |
| --- | --- | --- | --- | --- |
| 1,000 | 1,945 | 0.6 s | 0.6 s | 1.2 s |
| 5,000 | 9,732 | 2.3 s | 2.4 s | 4.7 s |
| 20,000 | 38,932 | 8.6 s | 9.8 s | 18.4 s |

Reading the 38-column workbooks takes most of the time; the matching itself is a single vectorised pandas join.
