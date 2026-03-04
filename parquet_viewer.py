import pandas as pd
from pathlib import Path

root_dir = Path(__file__).parent
parquet_path = root_dir / "data" / "master_data.parquet"
csv_path = root_dir / "data" / "export_filtered.csv"

parquet = pd.read_parquet(parquet_path)

csv = pd.read_csv(csv_path)

print(csv, parquet)