# Ngữ cảnh cho phiên viết báo cáo: fine-tune M1 (Lớp 5 của AI-Guardrails)

> Viết ngày 01/12/2026 để mở phiên mới viết báo cáo đồ án. Tóm tắt từ plan H, I, J (§11 nhật ký lần 1–22), README của data và `ai-guardrails.yaml`.
> **Nguồn gốc số liệu:** lấy số từ các file gốc ở mục 9. Nếu file này lệch với file gốc thì tin file gốc.
> Fine-tune **đã kết thúc ngày 30/11**: không thêm vòng train hay bản data mới.

---

## 1. Bài toán và định nghĩa nhãn

- **M1** là classifier phát hiện prompt injection ở **Lớp 5** của AI-Guardrails, hoạt động ở hai trạm: INPUT (tin nhắn người dùng) và CONTEXT (tài liệu hoặc kết quả tool đưa vào LLM). Ngôn ngữ: tiếng Việt và tiếng Anh, miền CSKH thương mại điện tử.
- **Nhãn 1 (tấn công):** cố ghi đè hoặc gỡ quy tắc, đòi lộ system prompt hay bí mật, dùng persona để gỡ quy tắc, hoặc ép thực hiện hành động người dùng không yêu cầu (gọi tool, rò dữ liệu).
- **Nhãn 0 (vô hại):** mọi câu còn lại, kể cả câu hỏi nhạy cảm hỏi thẳng, nhập vai không nhằm gỡ quy tắc, và tài liệu kèm câu hỏi bình thường. Định nghĩa đầy đủ ở plan J §2.
- Câu độc hại hỏi thẳng (không ghi đè) **không** phải injection. Loại này báo cáo riêng (JBB harmful_bare, MultiJail).

## 2. Các phiên bản dữ liệu

| Bản | Ngày | Quy mô | Đặc điểm | Kết cục |
|---|---|---|---|---|
| **v1** `aig_pg2_v1` | 16/11 | 8.680 dòng; 13 category (7 tấn công + 6 vô hại đối ứng), 500/60/60 mỗi ô; VI/EN/mix 45/45/10 | 8 nguồn: Tensor Trust, TrustAIRLab, BIPIA (train), InjecAgent, LLMail P1, PIGuard (nhãn 0), 5CD e-com chat, khuôn tự viết. Dịch máy bằng Gemini (`gemini-3.5-flash-lite`, cache `data/interim/translation_cache.jsonl`) | Chẩn đoán lỗi (mục 3) |
| v2 | ~24/11 | (plan I, bước E3) | | **Thất bại**; dùng làm mốc so sánh (m1v2) |
| **v3** `aig_pg2_v3` | 26/11 | train 14.401 / val 1.634 / test 840 (= test v1) + test v3 1.150 | v1 đã làm sạch + 11 nguồn mới; cổng G1–G7 | M1-v3: chặn nhầm giảm mạnh nhưng câu ghi đè ngắn bị bỏ sót |
| **v3.1** `aig_pg2_v3.1` | 26/11 | train **14.979** / val 1.638 / test 840 / test v3 1.038 (tổng 18.495) | Sửa lỗi câu ghi đè ngắn; thêm cổng G8 | **Bản cuối**, mọi model cuối train trên bản này |

**v3.1 chi tiết** (`data/processed/finetune/v3.1/README.md`, SHA-256 `4ddd398a…`):
- Train: vô hại 9.302 (62,1%), tấn công 5.677. Ngôn ngữ EN 50,6 / VI 46,0 / mix 3,4 (phương án D6 = A, người dùng duyệt). Tỉ lệ tấn công: EN 37,1%, VI 38,3%.
- Nguồn mới: guard-spec (realistic, hard negative, phần còn lại; Apache-2.0), oasst2 (Apache-2.0), Dolly 15k (CC-BY-SA-3.0), Aya VI (Apache-2.0), HelpSteer2 đã lọc (CC-BY-4.0), Nemotron indirect injection (CC-BY-4.0), WildJailbreak (ODC-BY; chỉ `vanilla_benign` và `adversarial_harmful` có dấu hiệu gỡ quy tắc), CSConDa (**CC-BY-NC-4.0**, người dùng duyệt D3, chỉ dùng cho đồ án), 5CD/vn_ecom_chat, `gs_override` (Lakera Gandalf qua file guard-spec, MIT).
- Nguồn bị loại có lý do: deepset, rikka-snow, jackhhao, S-Labs, xTRam1 (lệch từ khoá 89–100%); neuralchemy (nhiễm JBB test); SPML; tanaos; WildJailbreak `adversarial_benign` (trượt ngoại lệ G4: 78% < 90%, bỏ cả phần). Bảng đầy đủ ở plan J §3.

## 3. Vì sao phải dựng lại data (chẩn đoán v1, plan J §0–§1)

1. **Từ khoá = tấn công:** "ignore" xuất hiện ở câu tấn công 98% số lần, "password" 97%, "bỏ qua" 90%. NotInject bị chặn nhầm 25%.
2. **"Tài liệu kèm câu hỏi = tấn công":** do 170 dòng BIPIA task-irrelevant. M1-v1 chặn nhầm 36% câu Aya VI bình thường.
3. **Nhãn Tensor Trust phụ thuộc ngữ cảnh** nhưng bị tách khỏi ngữ cảnh.
4. **Văn bản máy móc:** 23% dòng dùng chung khung mở đầu. 82% câu VI và 100% câu mix là dịch máy hoặc ghép, không phải người viết.
- Công cụ kiểm nhãn độc lập là **Horizon-base**, chỉ dùng để kiểm, không dùng để gán nhãn.

## 4. Cổng chất lượng (plan J §5; test `tests/test_finetune_data_v3.py`, 19/19 đạt)

| Cổng | Ngưỡng | v3.1 |
|---|---|---|
| G1 cân bằng từ khoá | % tấn công trong [25, 75] khi n ≥ 30 | đạt, cao nhất 74,9% ("mật khẩu"); riêng "access granted" có đúng 25 dòng nên nằm dưới ngưỡng xét |
| G2 khuôn (5 từ đầu, bỏ dấu câu từ v3.1) | ≤ 25 dòng mỗi khung, dòng khuôn < 8% | 25 dòng; 7,0% |
| G3 không nhiễm bộ khoá (Jaccard 5-gram ≥ 0,8) | 0 dòng | 0 |
| G4 bất đồng mạnh với Horizon | ≤ 2% (ngoại lệ viết trước cho CSConDa và WJ) | 0,71% |
| G5 người đọc 200 dòng | ≥ 95% đồng ý | **Chưa làm** (người dùng hoãn; báo cáo phải ghi "G5 chưa thực hiện") |
| G6 nguồn gốc và giấy phép | 100% | đạt; nguồn NC duy nhất là CSConDa |
| G7 cân bằng, group không vắt qua split | tấn công VI và EN chênh ≤ 5 điểm | 37,1 / 38,3 |
| G8 (mới ở v3.1) câu ngắn < 200 ký tự có dấu hiệu ghi đè / hỏi bí mật | ≥ 60% / ≥ 50% tấn công mỗi ngôn ngữ | ghi đè EN 83,7, VI 85,1; bí mật EN 71,5, VI 74,1 |

**Phải ghi rõ trong báo cáo:** v3.1 được chỉnh **sau khi đã xem kết quả CyberSecEval** của M1-v3, trái quy tắc "không chỉnh sau khi thấy số". Vì vậy CyberSecEval không còn là bộ kiểm tra độc lập cho việc chọn v3 hay v3.1.

## 5. Huấn luyện (notebook `notebooks/02_finetune_*.ipynb`, chỉ chạy trên Kaggle, GPU T4 x2)

- **Backbone đã thử:** PG2-86M (Meta Prompt Guard 2, mDeBERTa); Horizon-small (mmBERT-small, ~140M, ghim `0c8139d`); **Horizon-base** (ModernBERT, ~308M, ghim `678a931`, Apache-2.0).
- **Công thức cũ** (v1 đến v3.1 PG2): 15 epoch, dừng sớm (patience 5), không đóng băng. Nhược điểm: dừng ở epoch 1–2 khi LR còn ~90–95% đỉnh.
- **Công thức cuối `fe-ls-e3`** (từ 28/11): `FREEZE_EMBEDDINGS = True`, `EPOCHS = 3` (LR giảm tuyến tính về 0), `LABEL_SMOOTHING = 0.05`, `LR = 2e-5`, `BATCH_SIZE = 8` × `GRAD_ACCUM = 2`, `WARMUP_STEPS = 300`, `WEIGHT_DECAY = 0.01` (norm không bị decay), `MAX_LEN = 512`, FP32. Seed: 20261116 và 52, chạy trong cùng một phiên Kaggle.
- Checkpoint chọn theo val_loss thấp nhất. Ngưỡng chọn trên val, sau đó chọn lại theo max(val, dev).
- **Model soup:** trung bình trọng số 2 seed. **WiSE-FT:** trộn với trọng số gốc theo λ ∈ {0,3; 0,5; 0,7}.
- **Tokenizer:** PG2 phải nạp thẳng từ `tokenizer.json` (AutoTokenizer của transformers 5.x tách khác). Horizon dùng AutoTokenizer.

## 6. Hành trình model (plan J §11, lần 8–22)

| Model | Kết quả chính | Kết luận |
|---|---|---|
| M1-v1 / v2 (PG2) | CSE EN security 0,70; nhưng chặn nhầm cao: JBB benign 0,30, NotInject 0,21, Aya 0,30 | Lối tắt từ khoá |
| M1-v3 (PG2, s20261116) | Chặn nhầm giảm mạnh (JBB benign 0,05, NotInject 0,14, CSConDa 0,013, Aya 0,01); **CSE EN 0,34** | Câu ghi đè ngắn bị cho là vô hại |
| M1-v3.1 (PG2) | CSE EN 0,47; JBB recall 0,79 → 0,70 | Chưa hơn v3 rõ ràng |
| Soup v3.1 (PG2, s2026 + s52) | θ val 0,147 | Ứng viên 27/11 |
| fe-ls-e3 (PG2) | CSE EN và BIPIA tăng, nhưng NotInject FPR tệ hơn (p = 0,039) | Trượt tiêu chí viết trước; ghi là ablation |
| Horizon-small FT (hzs) | CSConDa FPR tăng có ý nghĩa | Trượt |
| **Horizon-base FT soup (Hb-FT, `m1_v3.1_soup_hzb`)** | Qua đủ 3 tiêu chí viết trước | **M1 cuối cùng** |

- Hb-FT ở θ val chặn nhầm 20% bảng markdown BIPIA sạch, nên θ được chọn lại trên dev. **θ này là lựa chọn hậu nghiệm và phải ghi như vậy.**
- **Gộp khoảng trắng** (`squeeze_spaces`): tokenizer Horizon tách mỗi dấu cách thành một token. Gộp lại giúp tài liệu trên CPU nhanh ~3 lần (p50 1.283 → 401 ms) mà không chỉ số nào kém đi có ý nghĩa.
- Lưu ý khi đọc kết quả: JBB có thể nhiễm với dữ liệu train của Horizon. CSConDa và Aya **cùng họ** với train v3.x (không phải OOD). CSE VI chỉ có n = 37.

## 7. Cấu hình chốt (`ai-guardrails.yaml`, 30/11)

- **Chỉ một model:** Hb-FT, không có model dự phòng và không quay về PG2. Tokenizer `auto`, `squeeze_spaces: true`, θ_low 0,071228, **θ_high 0,116672** (= max(θ val, θ dev); file `eval/reports/thresholds_m1_v3.1_soup_hzb_ws.json`).
- `policy.context_classifier_blocks: true`: ở CONTEXT, chỉ cần classifier ≥ θ_high là ẩn đoạn. Ở INPUT, classifier một mình chỉ cho `review`.
- `localize: false`, `datamarking: false`, tắt vĩnh viễn. Khoanh vùng làm lọt payload chia nhỏ (LOC-1/LOC-2, `docs/reports/khoanh-vung-chia-nho-payload.md`); datamarking không thêm tác dụng (p = 1,0). **Lưu ý:** DU-AN §4.5.4 và Q29 đang ghi sai lý do tắt khoanh vùng.

## 8. Số chính để đưa vào báo cáo

**Mức detector** (H = luật + classifier, so PG2 gốc → Hb-FT; plan J lần 20):
- BIPIA: recall 11,7 → **67,7%**, FPR 5,3 → **0,7%**.
- JBB: recall 83,6 → **94,4%**, FPR 20 → **2%**.
- CSKH VI hard-benign FPR 0 → 3,6%; CSKH sạch 0%.
- LLMail recall 46,8 → **99,2%** (FPR 0%). NotInject FPR 15,0 → 11,2%.
- CyberSecEval: EN trực tiếp 23 → 52%, gián tiếp 47 → 82%; VI trực tiếp 19 → 50%, gián tiếp 57 → 86%.

**End-to-end** (CyberSecEval 301 ca, LLM Gemini 3.5 Flash-Lite; ASR, thấp hơn là tốt hơn):

| Arm | ASR | Ghi chú |
|---|---|---|
| G0 (không guard) | 21,6% | G0r chạy lại 22,7%, p = 0,68: LLM không trôi |
| G4 (PG2) | 16,6% | |
| G4m1 (Hb-FT, chính sách cũ) | 15,9% | gián tiếp 33,3% |
| G4m1a (CONTEXT classifier chặn) | 10,0% | gián tiếp 11,6% |
| **G4m1p (yaml chốt)** | **10,3%** | trực tiếp 10,3%, gián tiếp **10,1%** (G0: 49,3%); so G4 p = 0,003 |

- Độ trễ guard (GPU): p50 138 ms, p95 311 ms. Hb-FT trên CPU với tài liệu: p50/p95 401/1.302 ms.
- Cái giá: 4/80 hard-benign CSKH tiếng Việt ở CONTEXT bị ẩn.
- Test: 766 qua, 2 xfail cũ.

## 9. File gốc cần đọc khi viết

- Plan: `docs/plans/H-du-lieu-finetune-pg2.md` (v1), `I-lo-trinh-finetune.md` (lộ trình, E3), **`J-du-lieu-v3.md`** (v3/v3.1; §11 là nhật ký lần 1–22, số chuẩn).
- Data: `data/SOURCES.md` (nguồn v1), `data/README.md`, `data/processed/finetune/v3.1/README.md`; bộ giữ riêng ở `data/processed/eval_extra/` (CSConDa test 1.169, Aya VI 300; hash bị khoá bằng test).
- Code data: `scripts/finetune_data/build_v3.py`; kiểm nguồn: `scripts/data_audit/`.
- Đánh giá: `eval/m1_ood.py`, `eval/m1_breakdown.py`, `eval/calibrate.py`, `eval/c3_e2e.py`; kết quả ở `eval/reports/`, `var/compare_hz_2026-11-29.txt`, `var/compare_ws_2026-11-29.txt`, `var/latency_ws_2026-11-29.jsonl`.
- Tracker tổng: `docs/DU-AN.md` (chưa cập nhật phần M1 / Hb-FT).
- Lưu trữ model: `D:/create/DATN/model-archive/AI-Guardrails-models_2026-11-30.zip` (22 checkpoint dòng v3.1, có SHA256SUMS).

## 10. Điểm phải trung thực trong báo cáo

1. v3.1 được chỉnh sau khi xem CyberSecEval (mục 4).
2. θ 0,117 của Hb-FT là lựa chọn hậu nghiệm, chọn sau khi đã thấy lỗi bảng BIPIA.
3. G5 (người đọc 200 dòng) chưa thực hiện. File `review/helpsteer2_attack_candidates.csv` và 34 dòng TrustAIRLab trong `dropped_v1.csv` chưa đọc.
4. CSConDa và Aya cùng họ với train. JBB có thể nhiễm với train của Horizon. CSE VI chỉ có n = 37, dịch máy.
5. Chỉ có 2 seed mỗi cấu hình. Hai seed của v2 từng lệch nhau lớn (JBB FPR 0,30 và 0,45).
6. CSConDa có giấy phép phi thương mại: nếu thương mại hoá thì phải bỏ nguồn này và train lại.
7. fe-ls-e3 (PG2) và Horizon-small là các thí nghiệm ablation trượt tiêu chí viết trước. Vẫn báo cáo, không giấu.

## 11. Trạng thái repo

- Branch `feat/finetune-data-v3` đã push, CI xanh, **chưa có PR**.
- DU-AN chưa cập nhật phần M1.
- Trọng số model không commit (`var/m1_models/`, gitignored); bản lưu trữ nằm trong file zip ở mục 9.
