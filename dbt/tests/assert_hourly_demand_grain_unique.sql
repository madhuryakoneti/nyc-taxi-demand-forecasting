-- Each (hour, zone) must appear exactly once. Returns offending rows.
select pickup_hour, pu_location_id, count(*) as n
from {{ ref('fct_hourly_zone_demand') }}
group by 1, 2
having count(*) > 1
