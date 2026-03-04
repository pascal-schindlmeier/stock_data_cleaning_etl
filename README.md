# Financial Data ETL Pipeline

Professionelle, feature-driven ETL Pipeline für Finanzmarktdaten (Aktien, ETFs, Kryptowährungen).
Dieses Projekt extrahiert Daten über die `yfinance` API, bereinigt sie nach quantitativen Standards und speichert sie in einem skalierbaren Parquet-Format für spätere Analysen (z.B. Portfoliovarianz, Risiko-Modellierung).

---

## Features

- **Multi-Asset Support**: Lade Aktien, ETFs und Kryptos in einem einheitlichen Schema.
- **Währungs-Harmonisierung**: Automatische Umrechnung aller Assets in eine Basiswährung (z.B. EUR) mithilfe historischer FX-Kurse.
- **Idempotentes Caching**: Lädt nur *neue* Datenpunkte herunter (inkrementelles Update), um API-Limits zu schonen und Geschwindigkeit zu maximieren.
- **Hochentwickelte Datenbereinigung**:
  - **Zeitzonen-Standardisierung**: Alle Zeitstempel werden auf UTC normiert und präzise behandelt.
  - **Krypto-Synchronisation**: Filtert Wochenenden aus Krypto-Daten, um sie mit Aktienmärkten vergleichbar zu machen.
  - **Outlier Detection**: Erkennt und entfernt unplausible Kurssprünge (> +100% / < -50% daily log returns).
  - **Smart Interpolation**: Füllt kleine Datenlücken (≤ 5%) linear auf; verwirft zu lückenhafte Datensätze.
- **Modus-Trennung (Config-Driven)**: Steuerung über `config.yaml` zwischen **Datenbank-Update** (API Calls) und **Offline-Export** (CSV Filter).

---

## Projektstruktur

```plaintext
.
├── config.yaml          # Zentrale Konfiguration (Ticker, Modi, Pfade)
├── main.py              # Entrypoint der Pipeline (Orchestrierung)
├── src/                 # Quellcode Module
│   ├── api_client.py        # yfinance Wrapper mit Caching-Logik
│   ├── data_cleaner.py      # Business Logic (Outliers, Missing Data, Timezones)
│   ├── currency_converter.py # Umrechnung von Fremdwährungen
│   └── __init__.py
├── tests/               # Unit-Tests (Pytest)
│   ├── test_api_client.py
│   ├── test_data_cleaner.py
│   ├── test_currency_converter.py
│   └── __init__.py
└── data/                # Output Directory (lokaler Cache & Master-Dateien)
```

---

## Installation & Setup

Stelle sicher, dass du Python 3.10+ installiert hast.

1. **Repository klonen / Projekt öffnen**

2. **Virtuelle Umgebung erstellen & aktivieren**
   ```bash
   # Linux / Mac
   python3 -m venv .venv
   source .venv/bin/activate

   # Windows
   python -m venv .venv
   .venv\Scripts\activate
   ```

3. **Abhängigkeiten installieren**
   ```bash
   pip install pandas numpy yfinance pyarrow fastparquet pyyaml pytest
   ```

---

## Konfiguration (`config.yaml`)

Die Steuerung erfolgt ausschließlich über die `config.yaml`. Sie ist in zwei Hauptbereiche unterteilt:

### 1. `database_update` (ETL Prozess)
Hier definierst du, welche Assets geladen und verarbeitet werden sollen.
- **run_update**: `true` aktiviert den Download/Update Prozess.
- **base_currency**: Zielwährung (z.B. "EUR"). Fremdwährungen werden automatisch konvertiert.
- **Assets**: Listen für `stocks`, `etfs`, `cryptos`. Gib jeweils `currency` und entweder:
  - `ticker` (empfohlen, direktes Yahoo Symbol wie `AAPL`, `VWCE.DE`, `BTC-USD`)
  - oder `isin` / `wkn` (wird per `yfinance` Search/Lookup auf ein Yahoo Symbol aufgelöst)
  - Wenn `ticker` gesetzt ist, hat dieser immer Priorität.

### 2. `csv_export` (Data Access)
Hier definierst du, wie Daten für externe Tools (Excel, R, Matlab) exportiert werden.
- **run_export**: `true` aktiviert den Export (läuft offline, nutzt `data/master_data.parquet`).
- **query**: Filterung nach Datum (`start_date`, `end_date`) und Tickern.
- **export_path**: Zielpfad der CSV-Datei.

**Beispiel:**
```yaml
database_update:
  run_update: true
  settings:
    base_currency: "EUR"
  assets:
    stocks:
      - ticker: "AAPL"
        currency: "USD"
    etfs:
      - isin: "IE00BK5BQT80"
        currency: "EUR"
      - wkn: "A1JX52"
        currency: "EUR"

csv_export:
  run_export: true
  query:
    start_date: "2023-01-01"
    tickers_to_export: ["AAPL"]
```

Hinweis: Nicht jedes `ISIN`/`WKN` Ergebnis ist eindeutig (mehrere Börsenplätze). Wenn du einen passenden Treffer gefunden hast, ist es stabiler, den aufgelösten Yahoo Ticker explizit in die Config zu übernehmen.

---

## Nutzung

Führe einfach die `main.py` aus. Die Pipeline liest die Config und führt die entsprechenden Schritte (Update und/oder Export) durch.

```bash
source .venv/bin/activate
python main.py
```

Der Output (Logs) informiert dich über den Fortschritt:
- "Fetching data for..."
- "Interpolating missing data..."
- "Successfully converted currencies..."
- "Successfully saved Master Dataset..."

---

## Testing

Das Projekt folgt dem Test-Driven-Development (TDD) Ansatz. Alle Module sind durch Unit-Tests abgesichert.

Ausführen aller Tests:
```bash
pytest
# oder detailliert
pytest -v
```

Die Tests decken ab:
- Korrekte Zeitzonen-Konvertierung.
- Logik der Outlier-Erkennung.
- Währungsumrechnungs-Mathematik inkl. Randfällen (fehlende FX-Kurse).
- Mocking der yfinance API (um Tests ohne Internetverbindung stabil zu halten).

---

## Daten-Schema (Output)

Die finale `.parquet` (und CSV) Datei hat folgendes **Long-Format**:

| Date (Index) | Ticker | Asset_Class | Currency | Close | Adjusted_Close | Volume |
|---|---|---|---|---|---|---|
| 2023-01-04... | AAPL | Stock | EUR | 115.42 | 115.42 | 10000 |
| ... | ... | ... | ... | ... | ... | ... |

---

## Disclaimer
Dieses Tool nutzt die Yahoo Finance API (via `yfinance`). Diese ist für den privaten, akademischen Gebrauch gedacht. Nutze das Tool verantwortungsvoll und beachte die Rate-Limits.