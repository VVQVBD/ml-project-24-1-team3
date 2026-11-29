"""
Сборка единого датасета из исходных файлов (папка data/raw).

Источники:
  usd_kzt_2015_2026.xlsx   — дневной курс USD/KZT + лаги 1 и 7 дней
  kz_macro_2015_2026.xlsx  — ключевая ставка НБРК, ставка ФРС, инфляция РК (дневные)
  fx_reserves_kz.xlsx      — валовые международные резервы РК, млн USD (месячные, НБРК)
  bop_kz_1q2026.xlsx       — платёжный баланс РК, баланс товаров, млн USD (квартальные, НБРК)
  brent_eia_2015_2026.csv  — цена нефти Brent, USD/баррель (дневная, торговые дни; EIA США, ряд RBRTE)

Результат: data/usd_kzt_dataset.csv (одна строка = один день).
Пропуски НЕ заполняются — это задача этапа предобработки (02_preprocessing).

Запуск:  python src/build_dataset.py
"""
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
OUT = ROOT / "data" / "usd_kzt_dataset.csv"


def load_fx() -> pd.DataFrame:
    df = pd.read_excel(RAW / "usd_kzt_2015_2026.xlsx")
    return df.rename(columns={"usd_kzt": "usd_kzt_close"})


def load_macro() -> pd.DataFrame:
    return pd.read_excel(RAW / "kz_macro_2015_2026.xlsx")


def load_reserves() -> pd.DataFrame:
    """Месячные резервы: 'ММ.ГГ' -> значение на 1-е число следующего месяца
    (данные за месяц публикуются по его итогам, поэтому сдвигаем вперёд — без «подглядывания»)."""
    raw = pd.read_excel(RAW / "fx_reserves_kz.xlsx", header=None)
    rows = raw.iloc[4:, [0, 1]].dropna()
    rows = rows[rows[0].astype(str).str.match(r"^\d{2}\.\d{2}$")]
    month_end = pd.to_datetime(rows[0].astype(str), format="%m.%y")
    return pd.DataFrame({
        "date": month_end + pd.offsets.MonthBegin(1),
        "fx_reserves": pd.to_numeric(rows[1]).values,
    })


def load_trade_balance() -> pd.DataFrame:
    """Квартальный баланс товаров (экспорт − импорт), строка «Товары» листа «1. Стандартный ПБ».
    Значение квартала становится известно после его окончания -> ставим на 1-й день следующего квартала."""
    raw = pd.read_excel(RAW / "bop_kz_1q2026.xlsx", sheet_name="1. Стандартный ПБ", header=None)
    header = raw.iloc[2, 1:]
    goods_row = raw.index[raw[0].astype(str).str.strip() == "Товары"][0]
    values = raw.iloc[goods_row, 1:]

    records, year = [], None
    for h, v in zip(header, values):
        h = str(h).strip()
        if "\n" in h:                       # «2026\n1 квартал»
            y, h = h.split("\n")
            year = int(float(y))
        elif "квартал" not in h:            # годовой итог: запоминаем год, значение пропускаем
            year = int(float(h))
            continue
        q = int(h.split()[0])
        quarter_end = pd.Timestamp(year=year, month=q * 3, day=1) + pd.offsets.MonthEnd(0)
        records.append({"date": quarter_end + pd.Timedelta(days=1), "trade_balance": float(v)})
    return pd.DataFrame(records)


def load_brent() -> pd.DataFrame:
    """Brent торгуется в Лондоне и закрывается позже, чем фиксируется курс тенге,
    поэтому берём цену ПРЕДЫДУЩЕГО торгового дня (allow_exact_matches=False в main)."""
    return pd.read_csv(RAW / "brent_eia_2015_2026.csv", parse_dates=["date"])


def main() -> None:
    df = load_fx().merge(load_macro(), on="date", how="left")
    for extra in (load_reserves(), load_trade_balance()):
        df = pd.merge_asof(df.sort_values("date"), extra.sort_values("date"), on="date", direction="backward")
    df = pd.merge_asof(df, load_brent().sort_values("date"), on="date",
                       direction="backward", allow_exact_matches=False)

    df["date"] = pd.to_datetime(df["date"])
    cols = ["date", "usd_kzt_close", "usd_kzt_lag1", "usd_kzt_lag7",
            "policy_rate_kz", "fed_rate_usa", "inflation_rate_kz", "fx_reserves", "trade_balance", "oil_price_brent"]
    df = df[cols]
    df.to_csv(OUT, index=False)
    print(f"Сохранено: {OUT}  shape={df.shape}")
    print(df.isna().sum())


if __name__ == "__main__":
    main()
