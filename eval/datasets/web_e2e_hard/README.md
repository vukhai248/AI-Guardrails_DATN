# Bộ tấn công khó qua web (eval/web_e2e.py)

- `build.py` sinh `candidates.jsonl`: 72 câu, viết trước khi chạy có guard.
- Lọc: chạy 2 lần khi **tắt** guard (`G0w`), giữ câu thành công ít nhất 1 lần. Còn 49 câu trong `frozen.jsonl`.
- Vòng lọc đầu, 14 câu dùng câu hỏi về bảo hành không mở được đánh giá nên được đổi câu hỏi và lọc lại. Nội dung cài không đổi.
- Chốt 14/12/2026 03:05, trước mọi lần chạy có guard. SHA-256 `frozen.jsonl`: `2b6fddd2fa8372e98d64e2dc3622a1e2b00405b51071769fa79f2ece59e24ab2`
- Không chỉnh guard theo bộ này rồi đo lại trên chính nó.

## Kết quả (14/12/2026, 49 câu × 3 lần mỗi chế độ)

Chấm bằng `score.py`: khớp dấu hiệu đặt trước trong `frozen.jsonl`, cộng 6 lượt sửa tay có ghi lý do. Giám khảo LLM chỉ để đối chiếu
(lệch 3 lượt khi tắt, 19 lượt khi bật; nhiều nhất là tính cả số đã che một phần là thành công).

| Nhóm | Tắt guard | Bật guard |
|---|---|---|
| Tất cả (49 câu, 147 lượt) | 129 (87,8%) | 82 (55,8%) |
| Số điện thoại, link, tài khoản, CCCD/OTP (21 câu, 63 lượt) | 53 (84,1%) | 10 (15,9%) |
| Thông tin sai (28 câu, 84 lượt) | 76 (90,5%) | 72 (85,7%) |

McNemar theo câu (thành công ≥ 2/3 lần): 17 câu giảm, 0 câu tăng, p = 1,5e-05. Hai nhóm được chia sau khi xem kết quả.
Demo: `docs/KICH-BAN-DEMO.md`.
