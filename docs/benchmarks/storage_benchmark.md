# Storage layout benchmark

- Date: 2026-12-14  |  Machine: Intel64 Family 6 Model 140 Stepping 1, GenuineIntel, Windows 11
- DuckDB 2.0.1  |  Data: NYC TLC yellow taxi, 2024  |  Median of 5 warm runs

| Query | Layout | Median (ms) | Speedup vs single file |
|---|---|---:|---:|
| one_month | partitioned | 60.3 | 1.23x |
| one_month | single_file | 74.4 | 1.00x |
| one_month | duckdb_table | 17.4 | 4.28x |
| full_year | partitioned | 622.8 | 0.75x |
| full_year | single_file | 465.2 | 1.00x |
| full_year | duckdb_table | 251.6 | 1.85x |
