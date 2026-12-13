-- One row per raw trip, with clean names and types. No rows are removed here.
with source as (
    select * from {{ source('raw', 'yellow_trips') }}
)

select
    cast(VendorID as integer)               as vendor_id,
    cast(tpep_pickup_datetime as timestamp)  as pickup_at,
    cast(tpep_dropoff_datetime as timestamp) as dropoff_at,
    cast(passenger_count as integer)        as passenger_count,
    cast(trip_distance as double)           as trip_distance,
    cast(RatecodeID as integer)             as rate_code_id,
    cast(PULocationID as integer)           as pu_location_id,
    cast(DOLocationID as integer)           as do_location_id,
    cast(payment_type as integer)           as payment_type,
    cast(fare_amount as double)             as fare_amount,
    cast(tip_amount as double)              as tip_amount,
    cast(total_amount as double)            as total_amount,
    date_diff('second', cast(tpep_pickup_datetime as timestamp), cast(tpep_dropoff_datetime as timestamp)) / 60.0
                                            as duration_minutes,
    cast("year" as integer)                 as source_year,
    cast("month" as integer)                as source_month
from source
