import pandas as pd
df = pd.read_parquet('data/master_data.parquet').head(300)
def nearest(x):
    return x.iloc[0] if not x.empty else None
out = df.groupby('Ticker').resample('M').apply(nearest)
print(out.index.names)
print(out.columns)
