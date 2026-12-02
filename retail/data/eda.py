"""Profiles and business views at their natural grains; descriptive associations only."""
import argparse
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from retail.contract import read_json, write_json
from retail.data.features import calendar_flags

def analyse(lake, output):
    batch = read_json(lake / "current.json")["batch_id"]
    silver = lake / "silver" / batch
    profile = read_json(silver / "profile.json")
    output.mkdir(parents=True, exist_ok=True)
    def get(name):
        return pd.read_parquet(silver / f"{name}.parquet")
    sales, oil = get("train"), get("oil")
    applicable = calendar_flags(sales.date, get("stores"), get("holidays_events"))
    by_day_store = sales.groupby(["date", "store_nbr"]).sales.agg(["sum", "count"])
    by_day_store["holiday"] = [pair in applicable for pair in by_day_store.index]
    daily = sales.groupby("date").sales.sum()
    store = sales.groupby("store_nbr").sales.sum().sort_values()
    family = sales.groupby("family").sales.sum().sort_values()
    promo = sales.groupby(sales.onpromotion.gt(0)).sales.mean()
    by_holiday = by_day_store.groupby("holiday")[["sum","count"]].sum()
    holiday = by_holiday["sum"] / by_holiday["count"]
    weekday = daily.groupby(daily.index.day_of_week).mean()
    month = daily.groupby(daily.index.month).mean()
    aligned = pd.concat([daily.rename("sales"), oil.set_index("date").dcoilwtico], axis=1,sort=True).dropna()
    q = sales.sales.quantile([0.25, 0.50, 0.75, 0.99])
    fence = float(q[0.75] + 1.5 * (q[0.75] - q[0.25]))
    nulls = {name: sum(p["nulls"].values()) for name,p in profile.items()}
    stats = {"rows": len(sales), "stores": len(store), "families": len(family),
             "highest_volume_store": int(store.index[-1]), "highest_volume_family": str(family.index[-1]),
             "row_mean_promoted": {str(k):float(v) for k,v in promo.items()},
             "row_mean_holiday": {str(k):float(v) for k,v in holiday.items()},
             "highest_mean_weekday_monday_zero": int(weekday.idxmax()), "highest_mean_month": int(month.idxmax()),
             "oil_daily_sales_pearson": float(aligned.corr().iloc[0,1]), "oil_paired_days": len(aligned),
             "zero_sales_pct": float(100 * sales.sales.eq(0).mean()), "upper_iqr_fence": fence,
             "above_fence_rows": int((sales.sales > fence).sum()), "quantiles": {str(k):float(v) for k,v in q.items()},
             "null_cells":nulls, "first_year_daily_mean":float(daily[daily.index.year==daily.index.year.min()].mean()),
             "last_year_daily_mean":float(daily[daily.index.year==daily.index.year.max()].mean())}
    write_json(output / "observations.json", stats)
    write_json(output / "data-profile.json", profile)
    fig, axes = plt.subplots(3,3,figsize=(17,12),layout="constrained")
    ax=axes.flat
    daily.rolling(28,min_periods=1).mean().plot(ax=ax[0], title="Daily sales Â· 28-day mean")
    store.tail(10).plot.barh(ax=ax[1],title="Ten largest stores Â· total sales")
    family.tail(8).plot.barh(ax=ax[2],title="Eight largest families Â· total sales")
    promo.rename(index={True:"Promoted",False:"No promotion"}).plot.bar(ax=ax[3],rot=0,title="Mean row sales by promotion")
    holiday.rename(index={True:"Holiday",False:"Other day"}).plot.bar(ax=ax[4],rot=0,title="Mean row sales by applicable holiday")
    weekday.plot.bar(ax=ax[5],rot=0,title="Mean daily sales by weekday (Mon = 0)")
    month.plot.bar(ax=ax[6],rot=0,title="Mean daily sales by month")
    ax[7].scatter(aligned.dcoilwtico, aligned.sales,s=5,alpha=0.3)
    ax[7].set(xlabel="Observed oil price",ylabel="Daily sales",title="Oil and daily sales")
    ax[8].hist(np.log1p(sales.sales),bins=55)
    ax[8].axvline(np.log1p(fence),color="tab:red",label="Upper IQR fence")
    ax[8].set(xlabel="log(1 + sales)",ylabel="Rows",title="Zero mass and right tail")
    ax[8].legend()
    fig.savefig(output / "retail-eda.png",dpi=115)
    plt.close(fig)
    pd.DataFrame([(n,c,count) for n,p in profile.items() for c,count in p["nulls"].items()],
                 columns=["table","field","missing_cells"]).to_csv(output/"missing-values.csv",index=False)
    print(output / "observations.json")

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--lake",type=Path,default=Path("lake"))
    p.add_argument("--out",type=Path,default=Path("reports/eda"))
    a=p.parse_args()
    analyse(a.lake,a.out)
