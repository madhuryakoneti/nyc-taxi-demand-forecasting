-- Guardrail: if cleaning removes more than 10% of raw rows, a rule is probably wrong
-- (or the source data changed). Fails by returning the summary row.
select *
from {{ ref('data_quality_summary') }}
where rule = 'removed_any_rule'
  and pct_of_raw > 10
