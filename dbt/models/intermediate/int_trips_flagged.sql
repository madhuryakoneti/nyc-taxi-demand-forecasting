-- Every raw trip plus one boolean per cleaning rule.
-- A NULL in a checked column counts as a failure (coalesce(..., true)).
-- Keeping the flags separate lets data_quality_summary count each rule.
select
    *,
    coalesce(date_trunc('month', pickup_at) <> make_date(source_year, source_month, 1), true)
        as flag_outside_file_month,   -- broken meter clocks (2002, 2008...) and trips filed in the wrong month
    coalesce(fare_amount <= 0, true)
        as flag_bad_fare,             -- zero or negative fares (refunds, voids)
    coalesce(trip_distance <= 0 or trip_distance > {{ var('max_trip_miles') }}, true)
        as flag_bad_distance,         -- zero-distance or implausibly long trips
    coalesce(duration_minutes <= 0 or duration_minutes > {{ var('max_trip_minutes') }}, true)
        as flag_bad_duration,         -- dropoff before pickup, or meter left running
    coalesce(pu_location_id not between 1 and 263, true)
        as flag_unknown_zone          -- 264 Unknown / 265 Outside NYC: cannot forecast a zone we cannot place
from {{ ref('stg_yellow_trips') }}
