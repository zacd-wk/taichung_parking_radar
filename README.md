# 台中車位雷達

以台中市政府地磁車位即時資料 + TDX 路段名稱／費用，在 Leaflet 地圖上顯示附近空車位。

## 本機執行
```
pip install -r requirements.txt
streamlit run app.py
```

## 資料來源與備援
- DATA.GOV（市府車位）：每 10 分鐘更新；失敗時沿用上次成功的資料。
- TDX 路段表：先即時呼叫（訪客每日 20 次，成功後快取 24 小時；失敗後 30 分鐘內不重試），失敗改讀 `data/taichung_segments.json`。
- 燈號：🟢 成功　🟡 TDX 使用備份檔　🔴 失敗

## 部署（Streamlit Community Cloud）
1. 推到公開 GitHub repo（記得包含 `data/taichung_segments.json`）
2. share.streamlit.io -> Create app -> 主檔案選 `app.py`

## 結構
- `app.py`：Streamlit 主程式
- `frontend/index.html`：Leaflet 地圖元件
- `data/taichung_segments.json`：TDX 路段備份

### data/

請把 TDX 路段原始檔存成 `taichung_segments.json` 放在這個資料夾。

下載網址（用瀏覽器開啟後另存）：
https://tdx.transportdata.tw/api/basic/v1/Parking/OnStreet/ParkingSegment/City/Taichung?$format=JSON

- 程式會先即時呼叫 TDX，失敗才讀這份備份檔。
- 路段名稱很少變動，需要時重新下載覆蓋即可。
