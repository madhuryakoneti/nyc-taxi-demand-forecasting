-- Reconciliation: trips in the hourly table must equal clean trips inside the grid range.
-- If they differ, rows were lost or double-counted in the aggregation.
with hourly as (
    select sum(trips) as n from {{ ref('fct_hourly_zone_demand') }}
),
trips as (
    select count(*) as n
    from {{ ref('fct_trips') }}
    where pickup_hour between timestamp '{{ var("start_hour") }}' and timestamp '{{ var("end_hour") }}'
)
select hourly.n as hourly_trips, trips.n as fct_trips
from hourly, trips
where hourly.n <> trips.n
