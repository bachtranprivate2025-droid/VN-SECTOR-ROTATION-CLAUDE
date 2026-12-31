# VN Sector Rotation

Dashboard xoay vòng 19 ngành ICB cấp 2 so với VNINDEX, **tự cập nhật mỗi phút trong phiên HOSE** — không cần Claude hay FinLens.

Trang: https://bachtranprivate2025-droid.github.io/VN-SECTOR-ROTATION-CLAUDE/

## Cách chạy

| Phần | Việc |
|---|---|
| `.github/workflows/live.yml` → `scripts/live_loop.py` | Một job chạy dài: 08:50–15:10 mỗi phút tính lại và đẩy `rotation.json` + `foreign.json` lên nhánh `live-data`. Tự chuyển ca trước giới hạn 6 giờ; cron chỉ là dự phòng |
| `scripts/build_live.py` | Tính chỉ số ngành, RS, điểm, RVOL, độ rộng, leader, khối ngoại |
| `scripts/vnsrc.py` | Đọc nguồn VPS và TradingView |
| `index.html`, `market.html` + `livesrc.js` | Trang Sector Rotation và trang Thị trường (bản đồ nhiệt, dẫn dắt, độ rộng, thanh khoản, khối ngoại); đọc nhánh `live-data` mỗi phút, lỗi thì dùng bản trong `data/` |

Nếu trang ngừng cập nhật: tab **Actions** → *Live data loop* → **Run workflow**.

## Nguồn dữ liệu

- **VPS**: giá, khối lượng, khối ngoại, VNINDEX, VN30 (thời gian thực) và lịch sử ngày.
- **TradingView**: số cổ phiếu lưu hành, P/E, P/B, ROE. Lỗi thì dùng số cổ phiếu trong `config/stocks_icb.json`.
- `config/stocks_icb.json`: phân ngành ICB (SSI, 31/12/2026). Mã niêm yết mới phải thêm tay.
- `data/finlens_base.json`: chỉ số ngành FinLens đến 11/12/2026; sau đó nối bằng lợi suất tự tính.

Đây là API không chính thức, có thể đổi hoặc bị chặn. Khi lỗi, trang giữ bản tốt gần nhất và báo số liệu chậm.

## Công thức

- Lợi suất ngành = bình quân theo vốn hóa của các mã (vốn hóa ≥ 300 tỷ hoặc GTGD ≥ 0,5 tỷ/phiên; ngành ít mã lấy từ 50 tỷ).
- Điểm = 0,15·RS ngày + 0,35·RS 1W + 0,5·RS 1M (so với VNINDEX).
- RVOL trong phiên = khối lượng hiện tại ÷ tỷ lệ khối lượng thường đạt tới giờ đó ÷ TB 20 phiên.
- Đối chiếu 179 phiên (đến 11/12/2026): tương quan thứ hạng ngành với FinLens 0,976; trùng trung bình 4,7/5 ngành top 5.
