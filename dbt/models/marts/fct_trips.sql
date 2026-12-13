-- Clean trips only: rows that pass every rule in int_trips_flagged.
-- Stored as a native DuckDB table, sorted by pickup time so time filters
-- can skip blocks (see docs/benchmarks/storage_benchmark.md).
select
    vendor_id,
    pickup_at,
    dropoff_at,
    date_trunc('hour', pickup_at) as pickup_hour,
    passenger_count,
    trip_distance,
    duration_minutes,
    pu_location_id,
    do_location_id,
    payment_type,
    fare_amount,
    tip_amount,
    total_amount
from {{ ref('int_trips_flagged') }}
where not (
       flag_outside_file_month
    or flag_bad_fare
    or flag_bad_distance
    or flag_bad_duration
    or flag_unknown_zone
)
order by pickup_at
