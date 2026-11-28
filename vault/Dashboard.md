# Dashboard

Requires the **Dataview** community plugin (Settings → Community plugins → Browse → Dataview → enable).

## Latest decisions
```dataview
TABLE asset, action, research_score, risk_score, reason_codes
FROM "Decisions"
SORT file.name DESC
LIMIT 25
```

## What the gate is rejecting, by reason
```dataview
TABLE length(rows) AS count
FROM "Decisions"
WHERE action = "REJECT"
FLATTEN reason_codes AS code
GROUP BY code
SORT length(rows) DESC
```

## Paper-only (research 60-85): candidates for calibration
```dataview
TABLE asset, research_score, risk_score
FROM "Decisions"
WHERE action = "PAPER"
SORT research_score DESC
LIMIT 25
```

## Executions
```dataview
TABLE asset, ok, avg_price, stop_price, flattened
FROM "Executions"
SORT file.name DESC
LIMIT 25
```
