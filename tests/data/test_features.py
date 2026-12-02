import numpy as np
import pandas as pd
from retail.contract import FEATURES
from retail.data.features import History
from workshop.fixtures import sample_tables

def test_all_horizons_ignore_future_observations_and_isolate_series():
    t=sample_tables()
    origin=t["train"].date.unique()[70]
    target=t["train"][t["train"].date.between(origin+pd.Timedelta(days=1),origin+pd.Timedelta(days=16))]
    def build():
        return History(t["train"],t["stores"],t["oil"],t["holidays_events"]).block(target,origin)
    before=build()
    t["train"].loc[t["train"].date>origin,"sales"]=1e8
    t["oil"].loc[t["oil"].date>origin,"dcoilwtico"]=1e8
    pd.testing.assert_frame_equal(before[FEATURES],build()[FEATURES])
    assert before.loc[before.horizon>7,"lag7"].isna().all()
    t["train"].loc[t["train"].store_nbr==2,"sales"]=99999
    pd.testing.assert_frame_equal(before.loc[before.store_nbr==1,FEATURES],build().loc[before.store_nbr==1,FEATURES])

def test_calendar_lags_are_exact_even_on_missing_days():
    t=sample_tables()
    origin=t["train"].date.unique()[70]
    removed=origin-pd.Timedelta(days=6)
    past=t["train"][t["train"].date!=removed]
    rows=t["train"][t["train"].date==origin+pd.Timedelta(days=1)]
    f=History(past,t["stores"],t["oil"],t["holidays_events"]).block(rows,origin)
    assert f.lag7.isna().all()
    s=past[(past.store_nbr==1)&(past.family=="BEVERAGES")&past.date.between(removed,origin)].sales
    row=f[(f.store_nbr==1)&(f.family=="BEVERAGES")].iloc[0]
    np.testing.assert_allclose([row.mean7,row.std7],[s.mean(),s.std(ddof=0)])

def test_holidays_apply_to_correct_geography_and_transfer_status():
    t=sample_tables()
    hist=History(t["train"],t["stores"],t["oil"],t["holidays_events"])
    for event in t["holidays_events"].itertuples():
        rows=t["train"][t["train"].date==event.date]
        f=hist.block(rows,event.date-pd.Timedelta(days=1))
        expected=[] if event.transferred else ([2] if event.locale=="Local" else [1,2])
        assert sorted(f.loc[f.holiday==1,"store_nbr"].unique())==expected
