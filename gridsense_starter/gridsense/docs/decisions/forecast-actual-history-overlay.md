# Forecast chart observed-history overlay

The Forecast Explorer compares the next `horizon` hours of persisted forecasts with
the preceding `horizon` hours of observed feeder load. The API returns recent samples
in an additive `actuals` field so the solid observed line is visible even though future
forecast timestamps do not yet have actual values. Missing observed hours remain null
and break the line; they are never filled with zero.

Affected consumers to review before merge:

- Forecast Explorer consumes the new `actuals` field.
- Operations Agent consumes `points` from the same route; the addition is optional and
  does not change its existing fields.
