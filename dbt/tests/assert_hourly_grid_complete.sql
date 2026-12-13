-- Every hour in the grid must have all 263 zones (zero-filled). Returns incomplete hours.
select pickup_hour, count(*) as zones
from {{ ref('fct_hourly_zone_demand') }}
group by 1
having count(*) <> 263
