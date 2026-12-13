import json
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta
import pandas as pd
import yfinance as yf
import config


class FundamentalEngine:
    def __init__(self, cache_ttl_days: int = 7):
        self.cache_dir = config.CACHE_DIR / "fundamentals"
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.cache_ttl = timedelta(days=cache_ttl_days)

    def _get_cached(self, ticker: str):
        path = self.cache_dir / f"{ticker}.json"
        if not path.exists():
            return None
        try:
            mtime = datetime.fromtimestamp(path.stat().st_mtime)
            if datetime.now() - mtime > self.cache_ttl:
                return None
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return None

    def _save_cache(self, ticker: str, data: dict):
        path = self.cache_dir / f"{ticker}.json"
        try:
            path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        except Exception:
            pass

    def _fetch_metrics(self, ticker: str) -> dict | None:
        cached = self._get_cached(ticker)
        if cached is not None:
            return cached

        try:
            stock = yf.Ticker(ticker)
            info = stock.info or {}
            fin = stock.financials
            bs = stock.balance_sheet

            sector = info.get("sector", "Unknown")

            # 1. Profitability & Efficiency
            roe = info.get("returnOnEquity")
            opm = info.get("operatingMargins")

            roce = None
            if (
                fin is not None and not fin.empty
                and bs is not None and not bs.empty
                and "EBIT" in fin.index
                and "Total Assets" in bs.index
            ):
                ebit = fin.loc["EBIT"].iloc[0]
                total_assets = bs.loc["Total Assets"].iloc[0]
                curr_liab = (
                    bs.loc["Current Liabilities"].iloc[0]
                    if "Current Liabilities" in bs.index
                    else 0
                )
                cap_employed = total_assets - curr_liab
                if pd.notna(ebit) and pd.notna(cap_employed) and cap_employed > 0:
                    roce = float(ebit / cap_employed)

            # 2. Consistent Growth
            rev_growth = info.get("revenueGrowth")
            eps_growth = info.get("earningsGrowth")

            # 3. Financial Health (with Balance Sheet fallbacks for NSE tickers)
            raw_dte = info.get("debtToEquity")
            dte = float(raw_dte / 100.0) if raw_dte is not None else None

            current_ratio = info.get("currentRatio")
            if current_ratio is None and bs is not None and not bs.empty:
                if "Current Assets" in bs.index and "Current Liabilities" in bs.index:
                    ca = bs.loc["Current Assets"].iloc[0]
                    cl = bs.loc["Current Liabilities"].iloc[0]
                    if pd.notna(ca) and pd.notna(cl) and cl > 0:
                        current_ratio = float(ca / cl)

            interest_cov = None
            if fin is not None and not fin.empty and "EBIT" in fin.index:
                ebit = fin.loc["EBIT"].iloc[0]
                int_row = next(
                    (r for r in ["Interest Expense", "Interest Expense Non Operating"] if r in fin.index),
                    None,
                )
                if int_row and pd.notna(ebit) and pd.notna(fin.loc[int_row].iloc[0]):
                    int_exp = abs(float(fin.loc[int_row].iloc[0]))
                    interest_cov = float(ebit / int_exp) if int_exp > 0 else 999.0
                elif dte is not None and dte <= 0.2:
                    # Effectively debt-free company where Yahoo omits interest row
                    interest_cov = 999.0

            # 4. Cash Flow & Valuation
            fcf = info.get("freeCashflow")
            peg = info.get("pegRatio")

            record = {
                "Sector": sector,
                "ROE": float(roe) if roe is not None else None,
                "ROCE": roce,
                "OPM": float(opm) if opm is not None else None,
                "Rev_Growth": float(rev_growth) if rev_growth is not None else None,
                "EPS_Growth": float(eps_growth) if eps_growth is not None else None,
                "Debt_To_Equity": dte,
                "Interest_Cov": interest_cov,
                "Current_Ratio": float(current_ratio) if current_ratio is not None else None,
                "FCF": float(fcf) if fcf is not None else None,
                "PEG": float(peg) if peg is not None else None,
            }
            self._save_cache(ticker, record)
            time.sleep(0.2)
            return record

        except Exception as e:
            print(f"[Fundamentals] Failed for {ticker}: {e}")
            return None

    def _evaluate(self, m: dict) -> tuple[bool, int]:
        if not m:
            return False, 0

        # Banks & NBFCs: require strong ROE >= 15% plus positive top & bottom line growth
        if m.get("Sector") == "Financial Services":
            roe = m.get("ROE") or 0
            eps_g = m.get("EPS_Growth") or 0
            rev_g = m.get("Rev_Growth") or 0
            score = sum([
                roe >= config.FUND_MIN_ROE,
                rev_g >= config.FUND_MIN_REV_GROWTH,
                eps_g >= config.FUND_MIN_EPS_GROWTH,
            ])
            passed = bool(roe >= 0.15 and rev_g > 0 and eps_g > 0 and score >= 2)
            return passed, score * 2

        checks = [
            (m.get("ROE") is not None) and (m["ROE"] >= config.FUND_MIN_ROE),
            (m.get("ROCE") is not None) and (m["ROCE"] >= config.FUND_MIN_ROCE),
            (m.get("OPM") is not None) and (m["OPM"] >= config.FUND_MIN_OPM),
            (m.get("Rev_Growth") is not None) and (m["Rev_Growth"] >= config.FUND_MIN_REV_GROWTH),
            (m.get("EPS_Growth") is not None) and (m["EPS_Growth"] >= config.FUND_MIN_EPS_GROWTH),
            (m.get("Debt_To_Equity") is not None) and (m["Debt_To_Equity"] <= config.FUND_MAX_DTE),
            (m.get("Interest_Cov") is not None) and (m["Interest_Cov"] >= config.FUND_MIN_INT_COV),
            (m.get("FCF") is not None) and (m["FCF"] > 0),
        ]
        score = int(sum(checks))

        # Hard safety floors (non-negotiable even if score >= 6/8)
        has_min_roe = (m.get("ROE") is not None) and (m["ROE"] >= 0.14)
        has_min_roce = (m.get("ROCE") is not None) and (m["ROCE"] >= 0.14)
        has_safe_debt = (m.get("Debt_To_Equity") is None) or (m["Debt_To_Equity"] <= config.FUND_MAX_DTE)
        has_positive_growth = (
                (m.get("Rev_Growth") is not None and m["Rev_Growth"] > 0)
                and (m.get("EPS_Growth") is not None and m["EPS_Growth"] > 0)
        )

        min_score = getattr(config, "FUND_MIN_SCORE", 6)
        passed = bool(
            has_min_roe
            and has_min_roce
            and has_safe_debt
            and has_positive_growth
            and score >= min_score
        )
        return passed, score

    def run(self, strong_df: pd.DataFrame) -> pd.DataFrame:
        if strong_df.empty:
            return pd.DataFrame()

        tickers = strong_df["Ticker"].tolist()
        total = len(tickers)
        print(f"Evaluating fundamentals for {total} technically strong stocks...")

        rows = []
        with ThreadPoolExecutor(max_workers=4) as pool:
            futures = {pool.submit(self._fetch_metrics, t): t for t in tickers}
            for idx, future in enumerate(as_completed(futures), 1):
                ticker = futures[future]
                m = future.result()
                if not m:
                    continue

                passed, score = self._evaluate(m)  # <-- Properly unpacks tuple!
                if passed:
                    rows.append({
                        "Ticker": ticker,
                        "Sector": m["Sector"],
                        "Fund_Score": f"{score}/8",
                        "ROE_%": round(m["ROE"] * 100, 1) if m["ROE"] is not None else None,
                        "ROCE_%": round(m["ROCE"] * 100, 1) if m["ROCE"] is not None else None,
                        "OPM_%": round(m["OPM"] * 100, 1) if m["OPM"] is not None else None,
                        "Rev_Growth_%": round(m["Rev_Growth"] * 100, 1) if m["Rev_Growth"] is not None else None,
                        "EPS_Growth_%": round(m["EPS_Growth"] * 100, 1) if m["EPS_Growth"] is not None else None,
                        "Debt_Equity": round(m["Debt_To_Equity"], 2) if m["Debt_To_Equity"] is not None else None,
                        "Int_Cov": round(m["Interest_Cov"], 1) if m["Interest_Cov"] is not None else None,
                        "Curr_Ratio": round(m["Current_Ratio"], 2) if m["Current_Ratio"] is not None else None,
                        "FCF_Cr": round(m["FCF"] / 1e7, 1) if m["FCF"] is not None else None,
                        "PEG": round(m["PEG"], 2) if m["PEG"] is not None else None,
                    })

        print(f"[Fundamentals] {len(rows)}/{total} technically strong stocks passed fundamental screening.")
        if not rows:
            return pd.DataFrame()

        fund_df = pd.DataFrame(rows)
        merged = pd.merge(strong_df, fund_df, on="Ticker", how="inner")
        return merged.sort_values("RS_Rank", ascending=False).reset_index(drop=True)
