import sys
import pandas as pd
from engine import *
for path in sys.argv[1:]:
    df,_=load_workbook(path)
    df=apply_thresholds(df)
    print(path, df["Employee Code"].nunique(),"employees")
    print(summarize(df))
    assert len(daily_view(df))==len(df)
    assert employee_summary(df)["Records"].sum()==len(df)
    for field,flag in [("Late Seconds","Late Record"),("Early Seconds","Early Record")]:
        assert (df[field].dropna()>=0).all()
        assert employee_summary(df)["Late Records" if flag=="Late Record" else "Early Exit Records"].sum()==df[flag].sum()
    assert (df["Working Seconds"].dropna()>=0).all()
    assert df.loc[df["Missing Punch"],"Working Seconds"].isna().all()
    assert not df.duplicated(["Employee Code","Date"]).any()
    match=df[(df["In Time"]=="11:00:05")&(df["Out Time"]=="19:00:57")]
    if not match.empty:
        assert match["Working Seconds"].eq(28852).all()
    match=df[(df["Employee Code"]=="OPPL142")&(df["Out Time"]=="18:31:57")]
    if not match.empty:
        assert match["Early Seconds"].eq(0).all()
    print("Workbook checks passed.")
