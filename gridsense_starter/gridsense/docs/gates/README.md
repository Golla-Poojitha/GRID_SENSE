# Reviewed model gates

Place an owner-reviewed JSON report here before invoking a model gate. Reports
must include `metric`, `direction`, champion and candidate validation/test
metrics, and non-negative tolerances (`min_relative_improvement` and
`max_test_regression`). Anomaly gates accept Recall@k, Precision@k, Lift@k, or
PR-AUC; forecast gates accept WAPE, MAE, RMSE, or skill. Use the model owner's
time-based holdout and document sample counts and limitations in the report.

No gate report or metric values are supplied by this starter. Promotion is an
explicit local action requiring an `--approved-by` identity; candidate training
does not execute it. Each service retains a one-step rollback pointer.
