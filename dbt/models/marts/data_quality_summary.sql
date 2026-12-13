-- How many raw rows each cleaning rule flags (one scan of the data).
-- Rules overlap, so the per-rule counts add up to more than removed_any_rule.
with counts as (
    select
        count(*)                          as raw_rows,
        count_if(flag_outside_file_month) as outside_file_month,
        count_if(flag_bad_fare)           as bad_fare,
        count_if(flag_bad_distance)       as bad_distance,
        count_if(flag_bad_duration)       as bad_duration,
        count_if(flag_unknown_zone)       as unknown_zone,
        count_if(flag_outside_file_month or flag_bad_fare or flag_bad_distance
                 or flag_bad_duration or flag_unknown_zone)
                                          as removed_any_rule
    from {{ ref('int_trips_flagged') }}
),

unpivoted as (
    select *
    from counts
    unpivot (rows_flagged for rule in (
        outside_file_month, bad_fare, bad_distance, bad_duration, unknown_zone, removed_any_rule
    ))
)

select
    rule,
    rows_flagged,
    raw_rows,
    round(100.0 * rows_flagged / raw_rows, 3) as pct_of_raw
from unpivoted
order by rows_flagged desc
