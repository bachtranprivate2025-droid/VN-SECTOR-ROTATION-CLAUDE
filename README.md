# VN Sector Rotation (Claude · FinLens)

Dashboard xoay vòng ngành Việt Nam theo **19 ngành ICB cấp 2**, benchmark **VNINDEX** — bản VN của [US Sector Rotation](https://bachtranprivate2025-droid.github.io/US-ECTOR-ROTATION-CLAUDE/).

Trang: https://bachtranprivate2025-droid.github.io/VN-SECTOR-ROTATION-CLAUDE/

- Performance ngày / 3D / 1W / 1M, RS vs VNINDEX, điểm RS đa khung, Sức mạnh /5, nhãn Rotation
- RS vs VNINDEX 10 phiên, Relative RVOL 10 phiên, rotation theo từng phiên
- Độ rộng ngành: % mã trên MA20 / MA50 / MA200 và thay đổi 5 / 20 phiên
- Khối ngoại + tự doanh ròng 10 phiên theo ngành (đủ 19 ngành), dòng tiền mua − bán chủ động, tỷ trọng giá trị giao dịch trong phiên
- P/E, P/B, ROE trung vị theo ngành
- Bản đồ leader: mã RS Rating cao nhất trong từng ngành (rổ thanh khoản FinLens ~219 mã)
- Chế độ **Trong phiên**: Perf ngành ước tính trong phiên + điểm LIVE trên chart

## Dữ liệu & cách cập nhật

Toàn bộ dữ liệu lấy từ **FinLens MCP**. FinLens chỉ gọi được trong Claude, nên dữ liệu được cập nhật bởi **tác vụ định kỳ của Claude** (10:40 · 11:40 · 14:40 · 15:40, thứ 2–6, giờ VN) hoặc khi bấm **⚡ Cập nhật live** trên trang (mở Claude với lệnh cập nhật sẵn). Quy trình chi tiết: [`UPDATE.md`](UPDATE.md).

```
FinLens MCP ──(Claude)──▶ data/inputs/latest.json ──▶ scripts/build_vn.py ──▶ data/rotation.json ──▶ index.html
                                             └──▶ data/history.json (chuỗi ~80 phiên, tự nối)
```

Mỗi lần push lên `main`, GitHub Actions (`.github/workflows/pages.yml`) deploy lại GitHub Pages.

### Chạy thử local
```bash
python3 scripts/build_vn.py --now 2026-11-27T15:40
python3 -m http.server 8000      # mở http://localhost:8000
```

## Tuỳ chỉnh
- Ngành, tên ngắn, màu, mã đại diện, chủ đề catalyst: `config/sectors.json`
- Ngưỡng rotation, công thức điểm: đầu file `scripts/build_vn.py`

Không phải khuyến nghị đầu tư.
