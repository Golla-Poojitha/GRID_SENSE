# Forecast chart observed-history overlay

The Forecast Explorer compares persisted forecasts with observed feeder load. Its
accuracy-window selector also controls the observed line range through the additive
`history_window` query parameter (`7d`, `14d`, `30d`, `90d`, or `all`). The API returns
those samples in an additive `actuals` field so the solid observed line visibly changes
when the selected window changes. Missing observed hours remain null and break the line;
they are never filled with zero. Callers that omit `history_window` continue to receive
an observed window matching the forecast horizon.

Affected consumers to review before merge:

- Forecast Explorer consumes the new `actuals` field.
- Operations Agent consumes `points` from the same route; the addition is optional and
  does not change its existing fields.
