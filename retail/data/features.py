"""Construct direct multi-horizon features from a bounded history for each origin."""
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

from retail.contract import FEATURES, FEATURE_VERSION, HORIZON, KEY, read_json, split_dates, write_json
from retail.data.ingest import publish_dir, write_pointer

DAY = pd.Timedelta(days=1)

def calendar_flags(dates, stores, events):
    applicable = events[~events.transferred & events.type.isin(["Holiday", "Transfer", "Additional", "Bridge"])]
    keys = set()
    for event in applicable.itertuples():
        selected = stores
        if event.locale == "Local":
            selected = stores[stores.city.eq(event.locale_name)]
        elif event.locale == "Regional":
            selected = stores[stores.state.eq(event.locale_name)]
        keys.update((event.date, int(store)) for store in selected.store_nbr)
    return keys

class History:
    def __init__(self, sales, stores, oil, events):
        self.history = sales.pivot(index="date", columns=["store_nbr", "family"], values="sales")
        self.history = self.history.sort_index().astype("float32")
        self.stores = stores.set_index("store_nbr")
        self.holidays = calendar_flags(self.history.index, stores, events)
        self.oil = oil.dropna(subset=["dcoilwtico"]).set_index("date").dcoilwtico.sort_index()

    def block(self, rows, origin):
        out = rows.copy()
        dt = out.date.dt
        out["origin"] = origin
        out["horizon"] = (out.date - origin).dt.days
        if not out.horizon.between(1, HORIZON).all():
            raise ValueError("Dates outside supported forecast horizon")
        out["day"], out["month"], out["year"], out["dow"] = dt.day, dt.month, dt.year, dt.day_of_week
        out["weekend"] = (out.dow >= 5).astype(int)
        out["payday"] = ((out.day == 15) | dt.is_month_end).astype(int)
        out["store_code"] = out.store_nbr.astype(str)
        out["cluster_code"] = out.store_nbr.map(self.stores.cluster).astype(str)
        for source, target in (("type", "store_type"), ("city", "city"), ("state", "state")):
            out[target] = out.store_nbr.map(self.stores[source])
        out["holiday"] = np.fromiter(((d,s) in self.holidays for d,s in zip(out.date,out.store_nbr)), dtype=np.int8)
        known_oil = self.oil.loc[:origin]
        out["oil_asof"] = known_oil.iloc[-1] if len(known_oil) else np.nan
        # Physical cut restricts every historical lookup, even if a caller passes all observed dates.
        window = self.history.reindex(pd.date_range(origin - 34 * DAY, origin))
        pairs = pd.MultiIndex.from_frame(out[["store_nbr", "family"]])
        series = window.columns.get_indexer(pairs)
        if (series < 0).any():
            raise ValueError("Unknown store/family series")
        values = window.to_numpy()
        horizon = out.horizon.to_numpy()
        def at(days_before_origin):
            valid = (days_before_origin >= 0) & (days_before_origin < len(values))
            result = np.full(len(out), np.nan, dtype=np.float32)
            result[valid] = values[len(values)-1-days_before_origin[valid], series[valid]]
            return result
        for lag in (7, 14, 28):
            out[f"lag{lag}"] = at(lag - horizon)
        same_day = (-horizon) % 7
        weeks = pd.DataFrame({k: at(same_day + k * 7) for k in range(4)})
        out["weekday_last"] = weeks.bfill(axis=1).iloc[:, 0].to_numpy()
        out["weekday_avg"] = weeks.mean(axis=1).to_numpy()
        for n in (7, 28):
            observed = window.iloc[-n:]
            out[f"mean{n}"] = observed.mean().to_numpy()[series]
            out[f"std{n}"] = observed.std(ddof=0).to_numpy()[series]
        if "sales" not in out:
            out["sales"] = np.nan
        cols = list(dict.fromkeys(["id", *KEY, "origin", "sales", *FEATURES]))
        return out[cols]

def gold(silver_dir, lake):
    batch = silver_dir.name
    lake = Path(lake)
    parent = lake / "gold" / batch
    parent.mkdir(parents=True, exist_ok=True)
    dest = parent / FEATURE_VERSION
    if not dest.exists():
        def load(name):
            return pd.read_parquet(silver_dir / f"{name}.parquet")
        train, future = load("train"), load("test")
        train = train.sort_values("date", kind="stable").set_index("date", drop=False)
        future = future.sort_values("date", kind="stable").set_index("date", drop=False)
        hist = History(train.reset_index(drop=True), load("stores"), load("oil"), load("holidays_events"))
        outer, holdout = split_dates(train.date)
        val_count = min(HORIZON * 2, max(1, len(outer) // 5))
        parts = {"fit": outer[:-val_count], "validation": outer[-val_count:], "holdout": holdout,
                 "forecast": pd.DatetimeIndex(future.date.unique()).sort_values()}
        with tempfile.TemporaryDirectory(dir=parent) as tmp:
            stage = Path(tmp) / "features"
            stage.mkdir()
            summary = {}
            for name, dates in parts.items():
                folder = stage / name
                folder.mkdir()
                origin = train.date.max() if name == "forecast" else dates.min() - DAY
                if name == "forecast" and (dates.max() - origin).days > HORIZON:
                    raise ValueError("Uploaded test exceeds the 16-day release horizon")
                count = 0
                while origin < dates.max():
                    start, end = max(dates.min(), origin + DAY), min(dates.max(), origin + HORIZON * DAY)
                    rows = (future if name == "forecast" else train).loc[start:end].reset_index(drop=True)
                    if len(rows):
                        block = hist.block(rows, origin)
                        block.to_parquet(folder / f"{origin.date()}.parquet", index=False)
                        count += len(rows)
                    origin += HORIZON * DAY
                summary[name] = {"start": str(dates.min().date()), "end": str(dates.max().date()),
                                 "dates": len(dates), "rows": count}
            load("sample_submission")[["id"]].to_parquet(stage / "submission_order.parquet", index=False)
            src = read_json(lake / "bronze" / batch / "manifest.json")
            write_json(stage / "manifest.json", {"feature_version": FEATURE_VERSION, "batch_id": batch,
                       "source_checksum": src["source_checksum"], "features": FEATURES, "partitions": summary})
            publish_dir(stage, dest)
    write_pointer(lake / "current.json", {"gold": dest.relative_to(lake).as_posix(), "batch_id": batch})
    return dest
