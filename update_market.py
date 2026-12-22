import os
import json
import time
import re
import requests
import pandas as pd
import yfinance as yf
from datetime import datetime

HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36',
    'Accept': 'application/json, text/javascript, */*; q=0.01'
}

def clean_number(val_str):
    if val_str is None:
        return 0.0
    clean = re.sub(r'[^\d\.\-]', '', str(val_str))
    try:
        return float(clean) if clean else 0.0
    except ValueError:
        return 0.0

# -------------------------------------------------------------------------
# 1. 抓取上市 (TWSE) 與上櫃 (TPEx) 官方當日收盤行情、開盤價與產業別
# -------------------------------------------------------------------------
def fetch_all_quotes():
    stocks = {}
    print("正在請求證交所 (TWSE) 上市收盤行情...")
    try:
        url_twse = "https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX?response=json&type=ALLBUT0999"
        res = requests.get(url_twse, headers=HEADERS, timeout=25)
        if res.status_code == 200:
            data = res.json()
            rows = []
            if 'tables' in data:
                for t in data['tables']:
                    if '每日收盤行情' in t.get('title', ''):
                        rows = t.get('data', [])
                        break
            if not rows:
                rows = data.get('data9', [])

            for row in rows:
                code = str(row[0]).strip()
                name = str(row[1]).strip()
                if len(code) != 4 or not code.isdigit():
                    continue

                vol_shares = clean_number(row[2])
                open_price = clean_number(row[5])
                price = clean_number(row[8])
                if open_price <= 0:
                    open_price = price

                sign_raw = str(row[9]).lower()
                diff_val = clean_number(row[10])

                if '-' in sign_raw or 'green' in sign_raw:
                    diff = -abs(diff_val)
                elif '+' in sign_raw or 'red' in sign_raw:
                    diff = abs(diff_val)
                elif diff_val > 0:
                    diff = abs(diff_val)
                else:
                    diff = 0.0

                pre_close = price - diff
                change_rate = round((diff / pre_close) * 100, 2) if pre_close > 0 and diff != 0 else 0.0

                stocks[code] = {
                    'code': code, 'name': name, 'market': '上市',
                    'openPrice': open_price,
                    'price': price, 'change': round(diff, 2), 'changeRate': change_rate,
                    'yesterdayVol': int(vol_shares // 1000)
                }
            print(f"成功取得 {len(stocks)} 檔上市股票。")
    except Exception as e:
        print(f"上市行情抓取異常: {e}")

    print("正在請求櫃買中心 (TPEx) 上櫃收盤行情...")
    try:
        url_tpex = "https://www.tpex.org.tw/openapi/v1/tpex_mainboard_quotes"
        res = requests.get(url_tpex, headers=HEADERS, timeout=20)
        if res.status_code == 200:
            items = res.json()
            if isinstance(items, list):
                for item in items:
                    code = str(item.get("SecuritiesCompanyCode", item.get("Code", ""))).strip()
                    name = str(item.get("CompanyName", item.get("Name", ""))).strip()
                    if len(code) != 4 or not code.isdigit():
                        continue
                    open_price = clean_number(item.get("Open", 0))
                    price = clean_number(item.get("Close", 0))
                    if open_price <= 0:
                        open_price = price
                    diff = clean_number(item.get("Change", 0))
                    vol_shares = clean_number(item.get("TradingShares", 0))
                    pre_close = price - diff
                    change_rate = round((diff / pre_close) * 100, 2) if pre_close > 0 and diff != 0 else 0.0

                    stocks[code] = {
                        'code': code, 'name': name, 'market': '上櫃',
                        'openPrice': open_price,
                        'price': price, 'change': round(diff, 2), 'changeRate': change_rate,
                        'yesterdayVol': int(vol_shares // 1000)
                    }
                print(f"成功取得上櫃股票，累計全市場共 {len(stocks)} 檔股票。")
    except Exception as e:
        print(f"上櫃行情抓取異常: {e}")

    INDUSTRY_CODE_MAP = {
        "01": "水泥", "02": "食品", "03": "塑膠", "04": "紡織",
        "05": "電機機械", "06": "電器電纜", "07": "化學生技", "08": "玻璃陶瓷",
        "09": "造紙", "10": "鋼鐵", "11": "橡膠", "12": "汽車",
        "13": "電子", "14": "建材營造", "15": "航運", "16": "觀光餐旅",
        "17": "金融保險", "18": "貿易百貨", "19": "綜合", "20": "其他",
        "21": "化學", "22": "生技醫療", "23": "油電燃氣", "24": "半導體",
        "25": "電腦周邊", "26": "光電", "27": "通信網路", "28": "電子零組件",
        "29": "電子通路", "30": "資訊服務", "31": "其他電子", "32": "文化創意",
        "33": "農業科技", "34": "電子商務", "35": "綠能環保", "36": "數位雲端",
        "37": "運動休閒", "38": "居家生活"
    }

    industry_dict = {}
    for url in ["https://openapi.twse.com.tw/v1/opendata/t187ap03_L", "https://openapi.twse.com.tw/v1/opendata/t187ap03_O"]:
        try:
            r = requests.get(url, headers=HEADERS, timeout=15)
            if r.status_code == 200:
                for row in r.json():
                    c_code = str(row.get("公司代號", row.get("出表代號", ""))).strip()
                    ind_val = str(row.get("產業別", "")).strip()
                    if ind_val:
                        ind_key = ind_val.zfill(2) if ind_val.isdigit() else ind_val
                        ind_name = INDUSTRY_CODE_MAP.get(ind_key, ind_val.replace("業", ""))
                        industry_dict[c_code] = ind_name
        except Exception:
            pass

    for c, item in stocks.items():
        item['industry'] = industry_dict.get(c, "其他")

    return stocks

# -------------------------------------------------------------------------
# 2. 抓取當日三大法人買賣超 (上市 T86 + 上櫃：政府開放平台/OpenAPI 雲端防擋通道)
# -------------------------------------------------------------------------
def fetch_today_institutional_chips():
    chips_dict = {}
    print("正在請求證交所 (TWSE) 上市三大法人日報 (T86)...")
    try:
        url = "https://www.twse.com.tw/rwd/zh/fund/T86?response=json&selectType=ALLBUT0999"
        res = requests.get(url, headers=HEADERS, timeout=25)
        if res.status_code == 200:
            data = res.json()
            rows = data.get('data', [])
            for r in rows:
                code = str(r[0]).strip()
                if len(code) != 4 or not code.isdigit():
                    continue
                foreign_net_shares = clean_number(r[4]) if len(r) > 4 else 0
                trust_net_shares = clean_number(r[10]) if len(r) > 10 else 0
                chips_dict[code] = {
                    "foreignNet": int(foreign_net_shares // 1000),
                    "trustNet": int(trust_net_shares // 1000)
                }
            print(f"成功取得上市三大法人資料，共 {len(chips_dict)} 檔。")
    except Exception as e:
        print(f"上市三大法人抓取異常: {e}")

    print("正在請求上櫃三大法人日報 (政府資料開放平台官方鏡像通道)...")
    tpex_inst_count = 0

    try:
        gov_url = "https://quality.data.gov.tw/dq_download_csv.php?nid=24806&md5_url=bca594a87ad6ef29c5017fc4b78a9947"
        res = requests.get(gov_url, headers=HEADERS, timeout=25)
        if res.status_code == 200 and len(res.text) > 1000:
            lines = res.text.split("\n")
            for line in lines[1:]:
                cols = [c.strip().replace('"', '').replace(',', '') for c in line.split(',')]
                if len(cols) >= 11:
                    code = cols[0]
                    if len(code) == 4 and code.isdigit():
                        foreign_shares = clean_number(cols[7])
                        trust_shares = clean_number(cols[10])
                        chips_dict[code] = {
                            "foreignNet": int(foreign_shares // 1000),
                            "trustNet": int(trust_shares // 1000)
                        }
                        tpex_inst_count += 1
            if tpex_inst_count > 0:
                print(f"透過政府資料開放平台成功取得上櫃三大法人資料，共 {tpex_inst_count} 檔。")
    except Exception as e:
        print(f"上櫃通道 1 抓取異常: {e}")

    if tpex_inst_count == 0:
        print("切換至通道 2 (TPEx OpenAPI 官方直連通道)...")
        try:
            open_headers = {
                'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/124.0.0.0 Safari/537.36',
                'Accept': 'application/json'
            }
            url_tpex = "https://www.tpex.org.tw/openapi/v1/tpex_mainboard_institutional_investors"
            res = requests.get(url_tpex, headers=open_headers, timeout=25)
            if res.status_code == 200:
                items = res.json()
                if isinstance(items, list):
                    for item in items:
                        code = str(item.get("SecuritiesCompanyCode") or item.get("Code") or "").strip()
                        if len(code) != 4 or not code.isdigit():
                            continue

                        foreign_shares = clean_number(item.get("ForeignInvestorsNetBuySell") or item.get("外資及陸資買賣超股數") or 0)
                        trust_shares = clean_number(item.get("InvestmentTrustNetBuySell") or item.get("投信買賣超股數") or 0)

                        chips_dict[code] = {
                            "foreignNet": int(foreign_shares // 1000),
                            "trustNet": int(trust_shares // 1000)
                        }
                        tpex_inst_count += 1
                    print(f"透過通道 2 成功取得上櫃三大法人資料，共 {tpex_inst_count} 檔。")
        except Exception as e:
            print(f"上櫃通道 2 抓取異常: {e}")

    return chips_dict

# -------------------------------------------------------------------------
# 3. 三大法人滾動快取 (chips_history.json)
# -------------------------------------------------------------------------
def update_chips_rolling_cache(today_chips):
    cache_file = "chips_history.json"
    today_str = datetime.now().strftime("%Y%m%d")
    history = {}

    if os.path.exists(cache_file):
        try:
            with open(cache_file, "r", encoding="utf-8") as f:
                history = json.load(f)
        except Exception:
            history = {}

    history[today_str] = today_chips
    sorted_dates = sorted(history.keys(), reverse=True)[:5]
    trimmed_history = {d: history[d] for d in sorted_dates}

    with open(cache_file, "w", encoding="utf-8") as f:
        json.dump(trimmed_history, f, ensure_ascii=False, indent=2)

    computed_chips = {}
    all_codes = set(today_chips.keys())

    for code in all_codes:
        top3_dates = sorted_dates[:3]
        foreign_3d = sum(trimmed_history[d].get(code, {}).get("foreignNet", 0) for d in top3_dates)
        trust_3d = sum(trimmed_history[d].get(code, {}).get("trustNet", 0) for d in top3_dates)

        trust_streak = 0
        for d in sorted_dates:
            day_trust_net = trimmed_history[d].get(code, {}).get("trustNet", 0)
            if day_trust_net > 0:
                trust_streak += 1
            else:
                break

        foreign_streak = 0
        for d in sorted_dates:
            day_foreign_net = trimmed_history[d].get(code, {}).get("foreignNet", 0)
            if day_foreign_net > 0:
                foreign_streak += 1
            else:
                break

        computed_chips[code] = {
            "foreignNet3d": foreign_3d,
            "trustNet3d": trust_3d,
            "trustStreak": trust_streak,
            "foreignStreak": foreign_streak
        }

    return computed_chips

# -------------------------------------------------------------------------
# 4. TDCC 官方集保股權分散表 (holders_history.json)
# -------------------------------------------------------------------------
def update_holders_rolling_cache():
    cache_file = "holders_history.json"
    history = {}

    if os.path.exists(cache_file):
        try:
            with open(cache_file, "r", encoding="utf-8") as f:
                history = json.load(f)
        except Exception:
            history = {}

    print("正在請求 TDCC 臺灣集中保管結算所官方股權分散資料...")
    today_str = datetime.now().strftime("%Y%m%d")
    tdcc_url = "https://smart.tdcc.com.tw/opendata/getOD.ashx?id=1-5"
    
    try:
        res = requests.get(tdcc_url, headers=HEADERS, timeout=30)
        if res.status_code == 200:
            lines = res.text.strip().split("\n")
            if len(lines) > 100:
                cur_holders = {}
                date_key = today_str
                for line in lines[1:]:
                    parts = [p.strip().replace('"', '') for p in line.split(',')]
                    if len(parts) >= 6:
                        date_key = parts[0]
                        code = parts[1]
                        level = parts[2]
                        people_count = int(clean_number(parts[3]))
                        ratio = clean_number(parts[5])
                        if level == '15' and len(code) == 4 and code.isdigit():
                            cur_holders[code] = {
                                "ratio": ratio,
                                "count": people_count
                            }
                
                if cur_holders:
                    history[date_key] = cur_holders
                    print(f"成功取得 TDCC 集保資料，日期: {date_key}，共 {len(cur_holders)} 檔股票大戶人數與持股比。")
    except Exception as e:
        print(f"TDCC 資料請求失敗 (使用既有快取): {e}")

    sorted_weeks = sorted(history.keys(), reverse=True)[:3]
    trimmed_holders = {w: history[w] for w in sorted_weeks}

    with open(cache_file, "w", encoding="utf-8") as f:
        json.dump(trimmed_holders, f, ensure_ascii=False, indent=2)

    computed_holders = {}
    if len(sorted_weeks) >= 2:
        w_curr = sorted_weeks[0]
        w_prev1 = sorted_weeks[1]
        w_prev2 = sorted_weeks[2] if len(sorted_weeks) >= 3 else None

        for code, cur_data in trimmed_holders[w_curr].items():
            streak = 0
            cur_ratio = cur_data["ratio"] if isinstance(cur_data, dict) else cur_data
            cur_count = cur_data.get("count", 0) if isinstance(cur_data, dict) else 0

            prev1_val = trimmed_holders[w_prev1].get(code, cur_ratio)
            prev1_ratio = prev1_val["ratio"] if isinstance(prev1_val, dict) else prev1_val
            diff1 = cur_ratio - prev1_ratio

            if diff1 > 0:
                streak = 1
                if w_prev2:
                    prev2_val = trimmed_holders[w_prev2].get(code, prev1_ratio)
                    prev2_ratio = prev2_val["ratio"] if isinstance(prev2_val, dict) else prev2_val
                    diff2 = prev1_ratio - prev2_ratio
                    if diff2 > 0:
                        streak = 2

            computed_holders[code] = {
                "bigHolderRatio": cur_ratio,
                "bigHolderCount": cur_count,
                "bigHolderDiff": round(diff1, 2),
                "bigHolderStreak": streak
            }
    else:
        for code, cur_data in (trimmed_holders[sorted_weeks[0]].items() if sorted_weeks else []):
            cur_ratio = cur_data["ratio"] if isinstance(cur_data, dict) else cur_data
            cur_count = cur_data.get("count", 0) if isinstance(cur_data, dict) else 0
            computed_holders[code] = {
                "bigHolderRatio": cur_ratio,
                "bigHolderCount": cur_count,
                "bigHolderDiff": 0.0,
                "bigHolderStreak": 1
            }

    return computed_holders

# -------------------------------------------------------------------------
# 5. 抓取真實官方本益比 (PE) 與 EPS
# -------------------------------------------------------------------------
def fetch_financial_metrics():
    pe_dict = {}
    eps_dict = {}

    try:
        res = requests.get("https://www.twse.com.tw/rwd/zh/afterTrading/BWIBBU_d?response=json&selectType=ALL", headers=HEADERS, timeout=20)
        if res.status_code == 200:
            data = res.json()
            fields = data.get('fields', [])
            pe_col_idx = -1
            for idx, f in enumerate(fields):
                if '本益比' in f:
                    pe_col_idx = idx
                    break
            if pe_col_idx == -1: pe_col_idx = 4

            for row in data.get('data', []):
                code = str(row[0]).strip()
                if len(row) > pe_col_idx:
                    raw_val = str(row[pe_col_idx]).replace(',', '').strip()
                    if raw_val in ['-', 'N/A', '', '112', '113', '114', '115'] or '/' in raw_val:
                        pe_dict[code] = 0.0
                    else:
                        try:
                            val = float(raw_val)
                            if 0 < val < 500 and val != 114.0:
                                pe_dict[code] = round(val, 2)
                            else:
                                pe_dict[code] = 0.0
                        except ValueError:
                            pe_dict[code] = 0.0
    except Exception as e:
        print(f"上市本益比解析異常: {e}")

    try:
        res = requests.get("https://www.tpex.org.tw/openapi/v1/tpex_mainboard_peratio_analysis", headers=HEADERS, timeout=20)
        if res.status_code == 200:
            for item in res.json():
                code = str(item.get("SecuritiesCompanyCode", "")).strip()
                raw_pe = str(item.get("PriceEarningRatio", "")).replace(',', '').strip()
                if raw_pe in ['-', 'N/A', '', '112', '113', '114', '115'] or '/' in raw_pe:
                    pe_dict[code] = 0.0
                else:
                    try:
                        val = float(raw_pe)
                        if 0 < val < 500 and val != 114.0:
                            pe_dict[code] = round(val, 2)
                        else:
                            pe_dict[code] = 0.0
                    except ValueError:
                        pe_dict[code] = 0.0
    except Exception as e:
        print(f"上櫃本益比解析異常: {e}")

    for url in ["https://openapi.twse.com.tw/v1/opendata/t187ap14_L", "https://openapi.twse.com.tw/v1/opendata/t187ap14_O"]:
        try:
            res = requests.get(url, headers=HEADERS, timeout=20)
            if res.status_code == 200:
                for item in res.json():
                    code = str(item.get("公司代號", item.get("出表代號", ""))).strip()
                    raw_eps = str(item.get("基本每股盈餘（元）", item.get("基本每股盈餘", 0))).replace(',', '').strip()
                    try:
                        val = float(raw_eps)
                        eps_dict[code] = round(val, 2)
                    except (ValueError, TypeError):
                        pass
        except Exception:
            pass

    return pe_dict, eps_dict

# -------------------------------------------------------------------------
# 5.5 抓取當日融資融券餘額變化 (上市 TWSE MI_MARGN + 上櫃 TPEx)
# -------------------------------------------------------------------------
def fetch_margin_trading_changes():
    margin_dict = {}
    print("正在請求證交所 (TWSE) 上市融資融券彙總 (MI_MARGN)...")
    try:
        url_twse = "https://www.twse.com.tw/rwd/zh/marginTrading/MI_MARGN?response=json&selectType=ALL"
        res = requests.get(url_twse, headers=HEADERS, timeout=25)
        if res.status_code == 200:
            data = res.json()
            rows = []
            if 'tables' in data:
                for t in data['tables']:
                    if '融資融券彙總' in t.get('title', ''):
                        rows = t.get('data', [])
                        break
            for r in rows:
                code = str(r[0]).strip()
                if len(code) != 4 or not code.isdigit():
                    continue
                margin_prev = int(clean_number(r[5]))
                margin_curr = int(clean_number(r[6]))
                short_prev = int(clean_number(r[11]))
                short_curr = int(clean_number(r[12]))
                margin_dict[code] = {
                    "marginChange": margin_curr - margin_prev,
                    "shortChange": short_curr - short_prev,
                    "marginBalance": margin_curr,
                    "shortBalance": short_curr
                }
            print(f"成功取得上市融資融券資料，共 {len(margin_dict)} 檔。")
    except Exception as e:
        print(f"上市融資融券抓取異常: {e}")

    print("正在請求櫃買中心 (TPEx) 上櫃融資融券明細...")
    tpex_count = 0
    try:
        url_tpex = "https://www.tpex.org.tw/openapi/v1/tpex_mainboard_margin_balance"
        res = requests.get(url_tpex, headers=HEADERS, timeout=25)
        if res.status_code == 200:
            items = res.json()
            if isinstance(items, list):
                for item in items:
                    code = str(item.get("SecuritiesCompanyCode") or item.get("Code") or "").strip()
                    if len(code) != 4 or not code.isdigit():
                        continue
                    margin_prev = int(clean_number(item.get("MarginPurchasePreviousBalance") or item.get("前資餘額(張)") or 0))
                    margin_curr = int(clean_number(item.get("MarginPurchaseBalance") or item.get("資餘額(張)") or 0))
                    short_prev = int(clean_number(item.get("ShortSalePreviousBalance") or item.get("前券餘額(張)") or 0))
                    short_curr = int(clean_number(item.get("ShortSaleBalance") or item.get("券餘額(張)") or 0))
                    margin_dict[code] = {
                        "marginChange": margin_curr - margin_prev,
                        "shortChange": short_curr - short_prev,
                        "marginBalance": margin_curr,
                        "shortBalance": short_curr
                    }
                    tpex_count += 1
                print(f"成功取得上櫃融資融券資料，共 {tpex_count} 檔。")
    except Exception as e:
        print(f"上櫃融資融券抓取異常: {e}")

    return margin_dict

# -------------------------------------------------------------------------
# 6. yfinance 批次下載真實日 K 線 (MA20, MA60, MACD, KD, 風報比 R/R)
# -------------------------------------------------------------------------
def fetch_real_kline_technicals(quotes):
    print("\n[yfinance] 開始批次下載真實歷史日 K 線並計算 MACD、KD 與風報比...")
    results = {}

    ticker_map = {f"{c}{'.TW' if item['market']=='上市' else '.TWO'}": c for c, item in quotes.items()}
    symbols = list(ticker_map.keys())
    batch_size = 80

    for i in range(0, len(symbols), batch_size):
        batch = symbols[i:i + batch_size]
        print(f"正在下載真實歷史 K 線 [{i+1} ~ {min(i+batch_size, len(symbols))} / {len(symbols)}]...")
        try:
            df = yf.download(" ".join(batch), period="6mo", interval="1d", group_by='ticker', threads=True, progress=False)
            for sym in batch:
                code = ticker_map[sym]
                try:
                    s_df = df[sym] if len(batch) > 1 else df
                    s_df = s_df.dropna(subset=['Close'])
                    if len(s_df) < 25:
                        continue

                    opens = s_df['Open']
                    highs = s_df['High']
                    lows = s_df['Low']
                    closes = s_df['Close']
                    vols = s_df['Volume']

                    ma20_s = closes.rolling(20).mean()
                    ma60_s = closes.rolling(60).mean()
                    ma20_vol_s = vols.rolling(20).mean()

                    # 1. 標準 MACD (12, 26, 9) 柱狀圖計算
                    ema12 = closes.ewm(span=12, adjust=False).mean()
                    ema26 = closes.ewm(span=26, adjust=False).mean()
                    dif = ema12 - ema26
                    dea = dif.ewm(span=9, adjust=False).mean()
                    macd_hist = dif - dea

                    cur_macd_hist = round(float(macd_hist.iloc[-1]), 2) if pd.notnull(macd_hist.iloc[-1]) else 0.0
                    prev_macd_hist = round(float(macd_hist.iloc[-2]), 2) if len(macd_hist) >= 2 and pd.notnull(macd_hist.iloc[-2]) else cur_macd_hist

                    # 2. 標準 9 日 KD (9, 3, 3) 計算
                    low_9 = lows.rolling(9, min_periods=1).min()
                    high_9 = highs.rolling(9, min_periods=1).max()
                    denom = (high_9 - low_9).replace(0, pd.NA)
                    rsv = ((closes - low_9) / denom * 100).fillna(50.0)

                    k_vals = [50.0]
                    d_vals = [50.0]
                    for r in rsv.iloc[1:]:
                        k_now = (2.0 / 3.0) * k_vals[-1] + (1.0 / 3.0) * float(r)
                        d_now = (2.0 / 3.0) * d_vals[-1] + (1.0 / 3.0) * k_now
                        k_vals.append(k_now)
                        d_vals.append(d_now)

                    cur_k = round(k_vals[-1], 1)
                    cur_d = round(d_vals[-1], 1)
                    prev_k = round(k_vals[-2], 1) if len(k_vals) >= 2 else cur_k
                    prev_d = round(d_vals[-2], 1) if len(d_vals) >= 2 else cur_d

                    cur_open = float(opens.iloc[-1]) if pd.notnull(opens.iloc[-1]) else float(closes.iloc[-1])
                    cur_close = float(closes.iloc[-1])
                    cur_ma20 = float(ma20_s.iloc[-1]) if pd.notnull(ma20_s.iloc[-1]) else cur_close
                    cur_ma60 = float(ma60_s.iloc[-1]) if pd.notnull(ma60_s.iloc[-1]) else cur_ma20
                    ma20_prev20 = float(ma20_s.iloc[-21]) if len(ma20_s) >= 21 and pd.notnull(ma20_s.iloc[-21]) else cur_ma20
                    cur_ma20_vol = int(ma20_vol_s.iloc[-1] // 1000) if pd.notnull(ma20_vol_s.iloc[-1]) else 100

                    # 3. 風報比 (Risk-Reward Ratio) 結構法計算
                    high_60 = float(highs.tail(60).max())
                    low_10 = float(lows.tail(10).min())

                    if cur_ma20 < cur_close and low_10 < cur_close:
                        support_price = max(cur_ma20, low_10)
                    elif low_10 < cur_close:
                        support_price = low_10
                    else:
                        support_price = round(cur_close * 0.93, 2)

                    is_breakout_60 = bool(cur_close >= high_60 * 0.999)
                    reward = max(0.0, high_60 - cur_close)
                    risk = max(0.01, cur_close - support_price)

                    if is_breakout_60:
                        risk_reward = 9.99
                    else:
                        risk_reward = round(min(9.9, reward / risk), 2)

                    results[code] = {
                        "klineOpen": round(cur_open, 2),
                        "ma20": round(cur_ma20, 2),
                        "ma60": round(cur_ma60, 2),
                        "ma20_prev20": round(ma20_prev20, 2),
                        "ma20Vol": max(50, cur_ma20_vol),
                        "isPriceGtMa20GtMa60": bool(cur_close > cur_ma20 > cur_ma60),
                        "isMa20Rising": bool(cur_ma20 > ma20_prev20),
                        "macdHist": cur_macd_hist,
                        "macdHistPrev": prev_macd_hist,
                        "k9": cur_k,
                        "d9": cur_d,
                        "k9Prev": prev_k,
                        "d9Prev": prev_d,
                        "targetPrice": round(high_60, 2),
                        "supportPrice": round(support_price, 2),
                        "riskReward": risk_reward,
                        "isBreakout60": is_breakout_60
                    }
                except Exception:
                    continue
        except Exception as e:
            print(f"批次異常: {e}")
            time.sleep(1)

    print(f"歷史技術指標、MACD、KD 與風報比計算完畢，成功數: {len(results)} 檔\n")
    return results

def main():
    print("==================================================")
    print("啟動全市場真實數據量價籌碼整合資料管線")
    print(f"執行時間: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("==================================================")

    quotes = fetch_all_quotes()
    if not quotes:
        print("未抓取到有效行情，終止流程。")
        return

    today_chips = fetch_today_institutional_chips()
    rolling_chips = update_chips_rolling_cache(today_chips)
    holders_data = update_holders_rolling_cache()
    pe_data, eps_data = fetch_financial_metrics()
    margin_data = fetch_margin_trading_changes()
    tech_data = fetch_real_kline_technicals(quotes)

    output = []

    for code, q in quotes.items():
        price = float(q['price'])
        vol = int(q['yesterdayVol'])

        pe = pe_data.get(code, 0.0)
        
        if code in eps_data:
            eps = eps_data[code]
        elif pe > 0 and price > 0:
            eps = round(price / pe, 2)
        else:
            eps = 0.0

        if pe > 0 and price > 0:
            eps4q = round(price / pe, 2)
        else:
            eps4q = eps
        is_eps4q_pos = (eps4q > 0)

        t = tech_data.get(code, {
            "klineOpen": q.get('openPrice', price),
            "ma20": price, "ma60": price, "ma20_prev20": price,
            "ma20Vol": max(50, vol), "isPriceGtMa20GtMa60": False, "isMa20Rising": False,
            "macdHist": 0.0, "macdHistPrev": 0.0,
            "k9": 50.0, "d9": 50.0, "k9Prev": 50.0, "d9Prev": 50.0,
            "targetPrice": price, "supportPrice": price, "riskReward": 0.0, "isBreakout60": False
        })
        
        open_price = float(q.get('openPrice', 0))
        if open_price <= 0:
            open_price = float(t.get('klineOpen', price))

        vol_ratio = round(vol / t['ma20Vol'], 2) if t['ma20Vol'] > 0 else 1.0

        c = rolling_chips.get(code, {"foreignNet3d": 0, "trustNet3d": 0, "trustStreak": 0, "foreignStreak": 0})
        foreign_net_3d = c['foreignNet3d']
        trust_net_3d = c['trustNet3d']
        trust_streak = c['trustStreak']
        foreign_streak = c.get('foreignStreak', 0)

        h = holders_data.get(code, {"bigHolderRatio": 0.0, "bigHolderCount": 0, "bigHolderDiff": 0.0, "bigHolderStreak": 0})
        big_holder_streak = h['bigHolderStreak']
        big_holder_ratio = h['bigHolderRatio']
        big_holder_count = h.get('bigHolderCount', 0)
        big_holder_diff = h['bigHolderDiff']

        m = margin_data.get(code, {"marginChange": 0, "shortChange": 0, "marginBalance": 0, "shortBalance": 0})

        output.append({
            "code": code,
            "name": q['name'],
            "market": q['market'],
            "industry": q.get('industry', '其他'),
            "openPrice": open_price,
            "price": price,
            "change": float(q['change']),
            "changeRate": float(q['changeRate']),
            "pe": pe,
            "eps": eps,
            "eps4Q": eps4q,
            "isEps4QPositive": is_eps4q_pos,
            "ma20": t['ma20'],
            "ma60": t['ma60'],
            "ma20_prev20": t['ma20_prev20'],
            "isPriceGtMa20GtMa60": t['isPriceGtMa20GtMa60'],
            "isMa20Rising": t['isMa20Rising'],
            "macdHist": t.get('macdHist', 0.0),
            "macdHistPrev": t.get('macdHistPrev', 0.0),
            "k9": t.get('k9', 50.0),
            "d9": t.get('d9', 50.0),
            "k9Prev": t.get('k9Prev', 50.0),
            "d9Prev": t.get('d9Prev', 50.0),
            "targetPrice": t.get('targetPrice', price),
            "supportPrice": t.get('supportPrice', price),
            "riskReward": t.get('riskReward', 0.0),
            "isBreakout60": t.get('isBreakout60', False),
            "yesterdayVol": vol,
            "ma20Vol": t['ma20Vol'],
            "volumeRatio": vol_ratio,
            "foreignNet3d": foreign_net_3d,
            "trustNet3d": trust_net_3d,
            "trustStreak": trust_streak,
            "foreignStreak": foreign_streak,
            "bigHolderStreak": big_holder_streak,
            "bigHolderRatio": big_holder_ratio,
            "bigHolderCount": big_holder_count,
            "bigHolderDiff": big_holder_diff,
            "marginChange": m['marginChange'],
            "shortChange": m['shortChange'],
            "marginBalance": m['marginBalance'],
            "shortBalance": m['shortBalance']
        })

    with open("market_stocks.json", "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print(f"成功輸出全市場股票！共計 {len(output)} 檔至 market_stocks.json")

if __name__ == "__main__":
    main()
