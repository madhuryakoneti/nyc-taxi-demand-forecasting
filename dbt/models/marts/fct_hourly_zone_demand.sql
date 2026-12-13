-- The forecasting table: one row per (hour, zone), including hours with ZERO trips.
-- Without zero-filling, a model never sees "no demand" and over-predicts quiet zones.
--
-- Daylight saving time (timestamps are NYC local time, no timezone):
--   * Spring forward: the 2 AM hour on the second Sunday of March does not exist,
--     so it has no trips anywhere. Hours with zero trips citywide are left out
--     instead of being filled with fake zeros.
--   * Fall back: the 1 AM hour on the first Sunday of November happens twice and
--     is merged into one hour, so demand looks about double. It is flagged.
with hours as (
    select generate_series as pickup_hour
    from generate_series(
        timestamp '{{ var("start_hour") }}',
        timestamp '{{ var("end_hour") }}',
        interval 1 hour
    )
),

trip_counts as (
    select
        pickup_hour,
        pu_location_id,
        count(*)          as trips,
        sum(total_amount) as revenue
    from {{ ref('fct_trips') }}
    group by 1, 2
),

active_hours as (   -- hours with at least one trip anywhere in the city
    select distinct pickup_hour from trip_counts
),

zones as (
    select location_id, borough, zone
    from {{ ref('dim_zones') }}
    where location_id between 1 and 263
),

grid as (
    select h.pickup_hour, z.location_id, z.borough, z.zone
    from hours h
    join active_hours a using (pickup_hour)
    cross join zones z
)

select
    g.pickup_hour,
    g.location_id                   as pu_location_id,
    g.borough,
    g.zone,
    coalesce(c.trips, 0)            as trips,
    coalesce(c.revenue, 0)          as revenue,
    (month(g.pickup_hour) = 11 and day(g.pickup_hour) <= 7
        and dayofweek(g.pickup_hour) = 0 and hour(g.pickup_hour) = 1)
                                    as is_dst_fallback_hour
from grid g
left join trip_counts c
    on c.pickup_hour = g.pickup_hour
   and c.pu_location_id = g.location_id
order by g.pickup_hour, g.location_id
