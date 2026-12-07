# Quy trình cập nhật dữ liệu (dành cho Claude)

File này là **lệnh chuẩn** cho mọi lần cập nhật: tác vụ định kỳ (10:40 · 11:40 · 14:40 · 15:40, T2–T6, giờ VN) và nút **⚡ Cập nhật live** trên trang. Làm đúng thứ tự, không hỏi lại người dùng, không đổi code nếu không có lỗi.

Repo: `bachtranprivate2025-droid/vn-sector-rotation-claude` (nhánh `main`). Trang: https://bachtranprivate2025-droid.github.io/VN-SECTOR-ROTATION-CLAUDE/

## 0. Chuẩn bị
1. Gắn repo với quyền push (`add_repo`, access `push`), clone `--depth 1` vào thư mục làm việc.
2. Nạp tool FinLens một lần bằng ToolSearch:
   `select:mcp__Finlens__market_today,mcp__Finlens__market_index_history,mcp__Finlens__screener_run,mcp__Finlens__flows_sector_flow,mcp__Finlens__flows_sector_intraday,mcp__Finlens__market_sector_snapshot`

## 1. Kéo dữ liệu FinLens (gọi song song được)
| # | Lệnh gọi | Ghi vào khối |
|---|---|---|
| a | `market_today(commentary_days=0, top_n=1)` | `market` |
| b | `market_index_history(code, days=5)` cho **VNINDEX**, **VN30** và 19 mã ngành: `0500 1300 1700 2300 2700 3300 3500 3700 4500 5300 5500 5700 6500 7500 8300 8500 8600 8700 9500` | `index` |
| b2 | **Chỉ lần chạy sau đóng cửa (≥ 15:05) hoặc khi được yêu cầu:** `market_index_history(code, days=5)` cho 78 ngành ICB cấp 4: `0533 0573 1353 1357 1733 1737 1753 1755 1757 1771 1775 2353 2357 2723 2727 2733 2737 2753 2757 2771 2773 2775 2777 2779 2791 2793 2797 2799 3353 3357 3533 3535 3537 3573 3577 3722 3726 3743 3763 3765 3767 3785 4533 4535 4537 4577 5337 5373 5377 5379 5553 5555 5557 5751 5753 5755 5757 5759 6535 6575 7535 7573 7575 7577 8355 8536 8538 8633 8637 8771 8773 8775 8777 8985 9533 9537 9572 9578`. Gộp chung vào `index.series` (cùng `index.dates`; ngành thiếu phiên nào thì ghi `null` ở phiên đó). Bỏ qua bước này ở các lần chạy trong phiên — biểu đồ cấp 4 chỉ dùng dữ liệu EOD. | `index` |
| c | `screener_run(conditions={"logic":"and","rules":[{"field":"chg_1w_pct","op":">=","value":-100}]}, sort_by="rs_score", sort_dir="desc", limit=200)` **và** cùng điều kiện với `sort_dir="asc", limit=40` (điều kiện này chỉ để tool trả thêm `values.chg_1w_pct`) | `screener` |
| d | `flows_sector_flow(days=10, top=20)` | `flow10` |
| e | `flows_sector_intraday(level=2, interval_minutes=60, top=3)` | `intraday` |
| f | `market_sector_snapshot(icb_code, days=10, top_n=1)` cho **đủ 19 mã ngành** ở bước b | `sectors` |

## 2. Ghi `data/inputs/latest.json` (ghi đè toàn bộ)
Chép số **đúng như tool trả về**, không làm tròn lại, không tự suy số.

```json
{
 "fetchedAt": "2026-11-30T10:41:00+07:00",
 "market": {"sessionDate": "<a.session_date>", "status": "<a.session_status>", "asOf": "<a.as_of>",
            "vnindexLast": <a.indices[VNINDEX].last>, "vnindexChg": <a.indices[VNINDEX].change_pct>},
 "index": {"dates": ["<5 ngày của VNINDEX, tăng dần>"],
           "series": {"VNINDEX": {"c": [5 close], "v": [5 volume]}, "8300": {"c": [...], "v": [...]}, "...": {}}},
 "screener": {"asOf": "<c.as_of>", "rows": "TICKER,EXCHANGE,ICB,close,chg_d_pct,chg_1m_pct,rs_score,avg_value_bil,chg_1w_pct\n..."},
 "flow10": {"from": "<d.period_from>", "to": "<d.period_to>", "rows": "icb_code,net_bil\n... (cả inflow lẫn outflow)"},
 "intraday": {"sessionDate": "<e.session_date>", "status": "<e.session_status>", "asOf": "<e.as_of>",
              "prevDate": "<e.prev_session_date>", "totalBil": <e.total_value_bil>,
              "rows": "icb_code,value_bil,share_pct,share_vs_prev_pp\n... (19 dòng)"},
 "sectors": {"asOf": "<f.as_of>", "flowFrom": "<f.flows.period_from>", "flowTo": "<f.flows.period_to>",
             "propTo": "<f.flows.proprietary_to>",
             "rows": "icb_code,ma20,ma50,ma200,ma50_chg5,ma50_chg20,composite,foreign_net,prop_net,pe_agg,pb_med,roe_med\n... (19 dòng)"}
}
```
Quy tắc:
- `index.dates` lấy theo VNINDEX. Một ngành chỉ được đưa vào `series` nếu 5 ngày của nó **trùng** 5 ngày VNINDEX; nếu lệch thì bỏ ngành đó (script giữ số cũ). Volume ghi số nguyên (bỏ `.0`).
- `screener.rows`: một dòng mỗi mã, giữ `icb_code` 4 chữ số (vd `0533`), ghi cả 2 lần gọi (trùng mã không sao, script tự lọc).
- `sectors.rows` (bước f) lấy theo thứ tự: `breadth.pct_above_ma20, pct_above_ma50, pct_above_ma200, ma50_change_5d, ma50_change_20d, breadth_composite`, `flows.foreign_net_bil, proprietary_net_bil`, `valuation.pe_aggregate, pb_median, roe_median`. Trường null thì để trống giữa hai dấu phẩy.
- Cột thứ 9 `chg_1w_pct` lấy từ `values.chg_1w_pct` — bắt buộc, dùng để tính **RS đa khung** từng mã (0,15·RS D + 0,35·RS 1W + 0,5·RS 1M).
- `rs_score` lấy từ `values.rs_score` (hoặc `rs_rating`).
- Mọi chuỗi CSV dùng `\n` giữa các dòng, không có dòng tiêu đề.

## 3. Build & kiểm tra
```bash
python3 scripts/build_vn.py
```
Phải in `OK data/rotation.json …` và `lỗi 0`. Nếu có lỗi: đọc thông báo, sửa đúng chỗ chép sai trong `latest.json`, chạy lại. Không sửa `history.json` bằng tay.

## 4. Commit & push
```bash
git add data/
git commit -m "data: FinLens <YYYY-MM-DD HH:MM> (<session>)"
git -c push.negotiate=true push origin main   # nếu bị từ chối: git pull --rebase origin main rồi push lại 1 lần
```
GitHub Actions tự deploy Pages (~1 phút). Trang tự tải lại mỗi 60 giây.

## 5. Báo kết quả (tiếng Việt, ngắn, có màu 🟢🟡⚠🔴)
- Phiên / trạng thái (trong phiên · đã đóng cửa · chờ EOD) và giờ dữ liệu.
- Top 3 và đáy 3 ngành theo điểm; nếu đang trong phiên thì thêm top 3 RS trong phiên.
- Rotation phiên gần nhất (xác nhận hay chưa); ngành có khối ngoại + tự doanh 10 phiên mạnh nhất / yếu nhất; ngành có độ rộng (% trên MA50) cao nhất / thấp nhất.
- Link trang.

## Ghi chú kỹ thuật
- `data/history.json` lưu chuỗi đóng cửa + khối lượng ~80 phiên của VNINDEX và 19 chỉ số ngành; mỗi lần cập nhật chỉ nối 5 phiên mới (trùng ngày thì ghi đè), nên lỡ vài lần cập nhật vẫn tự bù.
- Khi FinLens báo phiên mới hơn ngày cuối của chỉ số ngành (đang giao dịch, hoặc đã đóng cửa nhưng chưa dựng xong chỉ số EOD), trang hiển thị chế độ **Trong phiên**: Perf ngành ước tính từ rổ mã thanh khoản (trọng số GTGD).
- Danh sách ngành, mã đại diện, catalyst: `config/sectors.json`. Ngưỡng rotation và công thức điểm: đầu file `scripts/build_vn.py`.

- **Biểu đồ performance**: `data/history.json` giữ tối đa 260 phiên (VNINDEX, VN30, 19 ngành cấp 2, 78 ngành cấp 4). Build ghi thêm `data/l4.json` cho nút ICB cấp 4. Lịch sử cấp 4 bắt đầu từ 14/09/2026 và dài thêm mỗi ngày. Nạp lại lịch sử dài: tải `market_index_history(days=N)` mỗi mã thành file `{code,dates,c,v}` rồi chạy `python3 scripts/backfill_merge.py <thư mục>`.
