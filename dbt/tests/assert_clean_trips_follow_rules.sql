-- No row in fct_trips may break a cleaning rule. Returns offending rows.
select *
from {{ ref('fct_trips') }}
where fare_amount <= 0
   or trip_distance <= 0
   or trip_distance > {{ var('max_trip_miles') }}
   or duration_minutes <= 0
   or duration_minutes > {{ var('max_trip_minutes') }}
   or pu_location_id not between 1 and 263
