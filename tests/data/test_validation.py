import numpy as np
import pandas as pd
import pytest
from retail.contract import TABLES, split_dates, three_way_split
from retail.data.ingest import clean, bronze, silver
from workshop.fixtures import raw_fixture, sample_tables

def records():
    return sample_tables()["train"].head(6).astype("string")

def test_required_target_column():
    with pytest.raises(ValueError,match="required columns"):
        clean("train",records().drop(columns="sales"),{"stores":[1,2]})

@pytest.mark.parametrize(("field","value","code"),[("sales",None,"INVALID_SALES"),("sales","-0.2","INVALID_SALES"),
    ("date","2017-02-30","INVALID_DATE"),("store_nbr","99","UNKNOWN_STORE"),("onpromotion","1.2","INVALID_ONPROMOTION")])
def test_quarantine_retains_offending_value(field,value,code):
    raw=records()
    raw.loc[0,field]=value
    good,bad=clean("train",raw,{"stores":[1,2]})
    assert len(good)==5 and bad.error_code.tolist()==[code]
    assert pd.isna(bad.iloc[0][field]) if value is None else bad.iloc[0][field]==value

def test_exact_duplicate_and_conflicting_key_have_distinct_codes():
    raw=records().iloc[:2]
    both=pd.concat([raw,raw.iloc[:1],raw.iloc[1:].assign(sales="500")],ignore_index=True)
    good,bad=clean("train",both,{"stores":[1,2]})
    assert len(good)==1 and sorted(bad.error_code)==["DUPLICATE_KEY","DUPLICATE_KEY","EXACT_DUPLICATE"]

def test_bronze_replay_and_silver_referential_gate(tmp_path):
    raw=tmp_path/"raw"
    lake=tmp_path/"lake"
    raw_fixture(raw)
    test=pd.read_csv(raw/"test.csv")
    test.loc[0,"family"]="UNKNOWN"
    test.to_csv(raw/"test.csv",index=False)
    captured=bronze(raw,lake)
    assert bronze(raw,lake)==captured
    for name in TABLES:
        assert (raw/f"{name}.csv").read_bytes()==(captured/f"{name}.csv").read_bytes()
    with pytest.raises(ValueError,match="Silver validation failed"):
        silver(captured,lake)
    q=pd.read_parquet(lake/"silver"/captured.name/"quarantine/test.parquet")
    assert q.error_code.tolist()==["UNKNOWN_FAMILY"]

def test_split_uses_unique_dates_even_with_unequal_counts():
    days=pd.date_range("2017-01-01",periods=10)
    train,holdout=split_dates(np.repeat(days,np.arange(10,0,-1))[::-1])
    assert len(train)==8 and len(holdout)==2 and train.max()<holdout.min()

def test_three_way_split_uses_chronological_unique_dates():
    dates=pd.date_range("2017-01-01",periods=20)
    fit,validation,holdout=three_way_split(np.repeat(dates,3))
    assert (len(fit),len(validation),len(holdout))==(14,2,4)
    assert fit.max()<validation.min() and validation.max()<holdout.min()
