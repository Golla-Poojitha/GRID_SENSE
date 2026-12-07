"""Run scheduled/manual batch forecasting and error backfill."""
import argparse
import json

from app.services.inference import run_batch_forecast


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate next-24h feeder forecasts")
    parser.add_argument("--version", default=None, help="Optional model version override")
    parser.add_argument("--horizon", type=int, default=24)
    args = parser.parse_args()

    result = run_batch_forecast(model_version=args.version, horizon_hours=args.horizon)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
