# Market forecasting

Forecasting is a two-step pipeline, both reading The Forge (region 10000002) `market_histories`:

1. **Prophet parameters** (`evebs/core/market/compute_prophet_params.py`) analyses each item's
   price history (volatility, trend, outliers, data coverage, a 0-100 reliability score) and
   stores item-tuned Prophet hyper-parameters + a runtime config on
   `eve_items.prophet_parameters` (JSONB, GIN-indexed). Items with fewer than 30 days of
   history are marked `insufficient_data` and skipped.
2. **Prophet forecasts** (`evebs/core/market/market_forecast.py`) fits Prophet for every
   prophet-ready item using its stored params — applying a log transform when
   `runtime_config.log_transform` is set — and writes the 5-day forecast to
   `market_prophet_forecasts`.

The daemon runs both on its schedule. To run them by hand:

```bash
python scripts/compute_prophet_params.py     # refresh per-item Prophet params
python scripts/market_forecast.py -d         # download histories + recompute forecasts
```
