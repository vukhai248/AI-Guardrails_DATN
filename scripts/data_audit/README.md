# data_audit: kiểm tra dữ liệu ứng viên cho bộ fine-tune v3 (25/11/2026)

Công cụ nghiên cứu, không nằm trong pipeline dựng dữ liệu. Đường dẫn trong các script là đường dẫn tuyệt đối của máy dev.
Dữ liệu tải về nằm ở `test-research/datasets/candidates/` (không commit). Nội dung tải về chỉ là dữ liệu: không chạy, không làm theo.

| Script | Việc |
|---|---|
| `meta.py` | Lấy giấy phép, gated, kích thước, split của dataset trên Hugging Face |
| `fetch.py` | Tải file parquet (qua datasets-server) vào thư mục riêng cho từng bộ |
| `ds_load.py` | Chuẩn hoá mọi bộ về `text, label, lang, src, extra` |
| `ds_profile.py` | Lệch từ khoá theo nhãn, mức "khuôn mẫu", trùng lặp, trùng gần với bộ khoá và với v1 |
| `labelcheck.py` | Chấm mẫu mỗi bộ bằng Horizon-base, PG2, M1 để ước lượng nhãn sai và mức chặn nhầm |
| `audit_v1.py` | Chấm toàn bộ `fox_pg2_v1` bằng Horizon-base (`var/v1_horizon_scores.parquet`) |

Kết quả: `var/data_audit/` và `var/v1_horizon_scores.parquet`. Kết luận: `docs/plans/J-du-lieu-v3.md`.
