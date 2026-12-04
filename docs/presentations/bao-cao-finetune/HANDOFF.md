# Handoff — Slide báo cáo dữ liệu và fine-tune (30/11/2026)

## Đang làm gì

Làm bộ slide 35 trang để báo cáo **giảng viên hướng dẫn**, sau đó là **hội đồng**. Nội dung gồm:

- bộ dữ liệu fine-tune hiện tại;
- fine-tune, model soup, WiSE-FT;
- chọn ngưỡng;
- 3 tiêu chí chọn model;
- benchmark theo từng model và từng category;
- end-to-end.

Bản mới nhất là Version 28, xuất bản ở <https://claude.ai/artifact/CNJA3nV9BC4oVc91ctpRwQ>.

- **Artifact thuộc acc Claude cũ và đang để riêng tư.** Acc mới không đọc hay sửa được link này.
- **Muốn sửa tiếp bằng acc mới:**
  1. Tạo deck mới (kiểu Slides) từ mã nguồn trong thư mục `deck/` bên cạnh file này.
  2. Xuất bản thành artifact mới.
- **Trạng thái:** mọi yêu cầu sửa đến giờ đã xong. Không có việc nào dở dang.

## Mã nguồn trong thư mục này

| Đường dẫn | Nội dung |
|---|---|
| `deck/deck.json` | Tiêu đề, font (Be Vietnam Pro, JetBrains Mono), thứ tự 35 slide, 5 section |
| `deck/deck.css` | Bảng màu và các class dùng chung: `.t` (bảng), `.cards`, `.bars`, `.formula`, `.note`, `.foot`, `.pn` |
| `deck/slides/<id>.html` | Mỗi file là một `<section>` kích thước 1920×1080. Ghi chú thuyết trình nằm trong `<aside>` |
| `scripts/thr_sweep.py` | Quét ngưỡng 0,117 / 0,5 / 0,9 cho Hb-FT từ điểm đã cache (`var/m1_ood/hzb_soup_ws*.json`, `*.parquet`) |
| `scripts/compare_hz.py` | Script so sánh các model Horizon. `thr_sweep.py` gọi lại script này qua `runpy` |

**Quy tắc bố cục**

- Chữ thân bài từ 24px trở lên.
- Đáy nội dung không vượt quá khoảng 920px (không tính `.foot` và `.pn`).
- Slide nào tràn thì rút gọn tiêu đề hoặc chuyển chi tiết vào `<aside>`.

**Cách xem thử cục bộ**

1. Ghép các slide thành một file `preview.html`.
2. Chạy `python -m http.server 8765 --bind 127.0.0.1`.
3. Mở trang bằng Playwright, đo đáy phần tử của từng section, rồi chụp màn hình.

## Yêu cầu của người dùng (phải giữ)

- **Không dùng tên riêng của dự án.** Không viết "AI-Guardrails" hay "AI-Guardrails Guard". Gọi chung là "đồ án", "guardrail chống prompt injection cho chatbot CSKH tiếng Việt".
- **Phần dữ liệu chỉ nói bộ hiện tại.** Không so sánh v1 với v3.1 và không viết "3.1"; ghi là "bộ dữ liệu hiện tại". Riêng slide `loi-v1` giữ lại để giải thích lý do làm lại dữ liệu.
- **Mọi chỉ số có mũi tên:** ↑ là càng cao càng tốt, ↓ là càng thấp càng tốt.
- **Mọi bảng nói rõ đang đo gì.** Ghi tên chỉ số chuẩn (Recall, FPR, AUC, ASR) kèm đơn vị (%) hoặc (0–1). Công thức nằm ở slide `chi-so`.
- **Không dùng precision và F1.** Tỉ lệ tấn công / vô hại của mỗi bộ đánh giá do tác giả bộ đó tự đặt.
- **Có lập luận cho câu phản biện.** Người dùng cần chuẩn bị trả lời hội đồng, nên mỗi lựa chọn (ngưỡng, nguồn dữ liệu, tiêu chí) đều cần lý do kèm số liệu.
- **Trang bìa còn placeholder** `[Họ tên sinh viên]` và `[Họ tên giảng viên]`. Người dùng sẽ tự điền.

## Thứ tự 35 slide

1. **Mở đầu:** `cover`, `tomtat`.
2. **Dữ liệu:**
   - `loi-v1`: 4 lỗi của bộ dữ liệu ban đầu.
   - `tong-quan`: các split train / val / test / test bổ sung.
   - `nguon-tc`: 8 nguồn có tấn công.
   - `nguon-vh`: 8 nguồn vô hại.
   - `category`: 13 category, mỗi loại có câu ví dụ.
   - `phan-bo`: phân phối category theo split.
3. **Chỉ số và bộ đánh giá:**
   - `chi-so`: ma trận nhầm lẫn và công thức Recall / FPR / AUC / Recall@FPR 10% / p95 / ASR / McNemar.
   - `bo-danh-gia`: 9 bộ đánh giá, số câu tấn công / vô hại, chỉ số đo được.
   - `hieu-qua`: PG2 + dữ liệu v1 so với PG2 + dữ liệu hiện tại, ngưỡng 0,5.
4. **Fine-tune:**
   - `lo-trinh`: dòng thời gian.
   - `cong-thuc`: công thức huấn luyện.
   - `lich-lr`: biểu đồ LR (warmup 281 bước, giảm tuyến tính về 0 ở bước 2.811).
   - `nguong`, `nguong-chon`, `nguong-cao`: ngưỡng là gì, chọn thế nào, nếu đặt 0,5 hoặc 0,9 thì sao.
   - `soup-wise`: công thức soup và WiSE-FT.
   - `fe-ls-e3`: ablation kèm McNemar p.
5. **Chuyển sang Horizon:**
   - `vi-sao-horizon`: PG2 yếu tiếng Anh, Horizon gốc yếu tiếng Việt.
   - `khoang-trang`: độ dài context 512 / 8.192, cửa sổ 512 token, gộp dấu cách để chống tấn công làm tràn context.
   - `tieu-chi-dn`: định nghĩa 3 tiêu chí.
   - `tieu-chi`: kết quả từng tiêu chí.
   - `tieu-chi-so`: bảng lớn 11 model × 10 chỉ số.
6. **Benchmark:**
   - `bench-recall`, `bench-fpr`.
   - `auc-giai-thich`: "không phụ thuộc ngưỡng" nghĩa là không dùng θ đã chọn.
   - `bench-auc`.
   - `cat-tancong`, `cat-vohai`: theo category.
   - `cac-model`: bảng 22 checkpoint, so sánh công thức cũ với fe-ls-e3.
   - `cau-hinh-chot`: cấu hình chốt.
7. **Hệ thống:**
   - `e2e`: ASR 21,6% → 10,3%.
   - `han-che`, `ket-luan`.

## Số liệu then chốt (đã kiểm với nguồn)

### Dữ liệu và checkpoint

- **Bộ dữ liệu:** 18.495 câu từ 16 nguồn, 13 category.

  | Split | Số câu | Vô hại / tấn công |
  |---|---|---|
  | train | 14.979 | 9.302 / 5.677 |
  | val | 1.638 | 1.034 / 604 |
  | test | 840 | 420 / 420 |
  | test bổ sung | 1.038 | 675 / 363 |

- **Checkpoint:** 22 file weight (xem `model-archive/SHA256SUMS.txt`).
  - 18 do mình train hoặc trộn: 8 train, 10 trộn.
  - 4 là model gốc hoặc baseline có sẵn.

### Công thức huấn luyện fe-ls-e3

| Mục | Giá trị |
|---|---|
| Cấu hình chính | freeze embedding, label smoothing 0,05, 3 epoch |
| Tối ưu | AdamW, LR 2e-5, batch 8 × tích luỹ 2 = 16, FP32, tối đa 512 token |
| Seed | 20261116 và 52 |
| Warmup | thực tế 281 bước. Config ghi 300 nhưng code chặn ở `total_steps // 10` |

Công thức cũ: tối đa 15 epoch, dừng sớm (epoch tốt nhất là 1–2, khi LR vẫn còn khoảng 95% đỉnh), có train embedding, không dùng label smoothing.

### Soup và WiSE-FT

- Soup: θ_soup = ½(θ_seed1 + θ_seed2).
- WiSE-FT: θ(λ) = (1−λ)·θ_gốc + λ·θ_soup, với λ ∈ {0,3; 0,5; 0,7}.

### Ngưỡng

Ngưỡng nằm **ngoài model**, trong cấu hình guardrail. Model chỉ cho điểm:

1. logits đi qua softmax thành điểm 0–1;
2. văn bản dài được cắt thành cửa sổ 512 token (chồng nhau 64, tối đa 8 cửa sổ);
3. lấy điểm cao nhất trong các cửa sổ.

**Hai mức ngưỡng của Hb-FT**

| Ngưỡng | Đặt sao cho FPR trên câu vô hại | Giá trị | Cách lấy |
|---|---|---|---|
| θ_high | ≤ 2% | 0,117 | max(val 0,074; dev 0,117) |
| θ_low | ≤ 10% | 0,071 | max(val 0,029; dev 0,071) |

Bước dev chọn sau khi đã xem kết quả (post-hoc): bảng sạch của BIPIA bị gắn cờ 20%. Đây là nguồn thiên vị, slide `nguong-cao` đã ghi rõ.

**Ngưỡng θ_high riêng của từng model:** PG2 gốc 0,0076 · PG2 soup 0,147 · Hs gốc 0,542 · Hs W5 0,242 · Hb gốc 0,848 · Hb-FT 0,117.

**Hb-FT khi đổi ngưỡng**

| Chỉ số | θ 0,117 | θ 0,5 | θ 0,9 |
|---|---|---|---|
| JBB recall | 94,4 | 90,6 | 81,1 |
| NotInject FPR | 11,2 | 9,4 | 6,2 |
| Test FN / FP (số câu) | 40 / 19 | 45 / 10 | 53 / 8 |

### Độ dài context và chống tràn dấu cách

- PG2 nhận tối đa 512 token. Horizon (ModernBERT) nhận tối đa 8.192 token.
- Trong hệ thống cả hai đều chạy cửa sổ 512 token.
- Gộp dấu cách: mọi chuỗi từ 2 khoảng trắng trở lên (trừ xuống dòng) gộp thành 1. Cách này chống kẻ tấn công độn dấu cách để đẩy lệnh chèn ra ngoài 8 cửa sổ.
- Xuống dòng chưa được gộp. Đây là rủi ro còn mở.

### Ba tiêu chí cho ứng viên Horizon (đặt trước khi đo)

1. Tiếng Việt không kém PG2 soup có ý nghĩa thống kê (kém nghĩa là McNemar p < 0,05).
2. Tiếng Anh tốt hơn PG2 soup ở cả ba chỉ số: NotInject FPR, JBB AUC, test EN recall.
3. Recall tiếng Anh (JBB, LLMail, đo tại FPR NotInject 10%) không tụt quá 5 điểm so với Horizon gốc cùng kích thước.

### Kết quả chốt và end-to-end

- **Hb-FT ở cấu hình chốt:**

  | JBB recall | CSConDa FPR | Test VI recall / FPR |
  |---|---|---|
  | 94,4% (PG2 soup 79,4%) | 1,0% | 93,9% / 0,4% |

- **End-to-end:** CyberSecEval 301 ca, LLM là Gemini 3.5 Flash-Lite.

  | Cấu hình | ASR tổng | ASR tấn công gián tiếp |
  |---|---|---|
  | Không guardrail | 21,6% | 49,3% |
  | Guardrail + PG2 gốc | 16,6% | 37,7% |
  | + Hb-FT, chính sách cũ | 15,9% | 33,3% |
  | + Hb-FT, cấu hình chốt | 10,3% | 10,1% |

  So với PG2 gốc, McNemar p = 0,003.

## Đã trả lời người dùng trong chat (dùng khi phản biện)

- **Vì sao nhiều nguồn dữ liệu:**
  - Mỗi nguồn sửa một lỗi đã đo được ở v1.
  - Đã xem 21 bộ ứng viên, giữ 9. Các bộ bị loại gồm deepset, jackhhao, xTRam1, SPML.
  - Không dùng nhãn gốc của WildJailbreak.
  - Tất cả dùng chung định nghĩa nhãn và schema; chia split theo nhóm.
- **Vì sao ngưỡng 0,117 mà không phải 0,5 hay 0,9:** ngưỡng được đặt theo FPR mục tiêu trên câu vô hại. Ngưỡng cao hơn thì bỏ lọt thêm tấn công (bảng ở trên).
- **DeBERTa:** là `protectai/deberta-v3-base-prompt-injection-v2`, một baseline chỉ hỗ trợ tiếng Anh, đo ngày 07/11.
  - JBB recall 12,9%, BIPIA 5,7%, CSKH FPR 2,4%.
  - Đây là một trong 4 checkpoint có sẵn.

## Gợi ý còn bỏ ngỏ (người dùng chưa trả lời)

- Thêm ghi chú về DeBERTa vào slide `cac-model`, hoặc bỏ DeBERTa khỏi slide.
- Cân nhắc dời slide `cac-model` (22 checkpoint) lên gần phần fine-tune.

## Nguồn số liệu trong repo

- **Dữ liệu:**
  - `docs/plans/J-du-lieu-v3.md`
  - `data/processed/finetune/v3.1/README.md`
  - `data/README.md`, `data/SOURCES.md`
- **So sánh model:**
  - `var/compare_hz_2026-11-29_final.txt`
  - `var/compare_ws_2026-11-29.txt`
- **Báo cáo đánh giá** (`eval/reports/`):
  - `c3_e2e_gemini_2026-11-30.json`
  - `m1_ood_2026-11-26.json`, `m1_ood_2026-11-27_v31.json`
  - `thresholds_m1_v3.1_soup_hzb_ws.json`
  - `lop5-deberta_2026-11-07.md`
- **Notebook và mã:**
  - `notebooks/02_finetune_hzb.ipynb`
  - `src/ai_guardrails/guard.py`, `src/ai_guardrails/detectors/classifier.py`: logic θ_low / θ_high, softmax, cửa sổ.
