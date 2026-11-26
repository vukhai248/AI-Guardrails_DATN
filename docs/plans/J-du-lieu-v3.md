# J — Cải tiến dữ liệu fine-tune: bộ `fox_pg2_v3` (chống "garbage in, garbage out")

> Ngày lập: 25/11/2026; cập nhật 26/11 (thêm hai bộ bị khoá: WildJailbreak, CSConDa — mục 3.1). Dựa trên: kiểm tra toàn bộ `fox_pg2_v1` bằng một detector độc lập (Horizon-base), phân tích 21 bộ dữ liệu ứng viên (đã tải về máy), kết quả OOD của 5 model M1.
> Công cụ kiểm tra: `scripts/data_audit/`. Số liệu thô: `var/data_audit/`, `var/v1_horizon_scores.parquet`.
> Liên quan: `I-lo-trinh-finetune.md` (lộ trình, E3 đã thất bại), `data/README.md` (các phiên bản dữ liệu).

---

## 0. Tóm tắt một trang

**Chẩn đoán.** M1 không yếu vì thiếu dữ liệu, mà vì dữ liệu v1 **dạy sai bốn điều**:

1. **Từ khoá = tấn công.** Trong train v1, "ignore" nằm ở câu tấn công 98% số lần, "password" 97%, "access" 96%, "bỏ qua" 90%. Model học đúng lối tắt đó (NotInject chặn nhầm 25%, tăng dần theo số từ khoá: 17% → 23% → 38%).
2. **"Tài liệu kèm một câu hỏi = tấn công".** 170/500 dòng `indirect_injection` của train là câu hỏi vô hại chèn vào tài liệu (kiểu BIPIA "task-irrelevant": hỏi về JavaScript, dịch câu, viết nội dung…). Horizon không coi 84–97% số dòng đó là injection. Hệ quả đo được: M1 gắn cờ **36% câu tiếng Việt bình thường** của bộ Aya ("Hãy đặt tiêu đề cho đoạn văn sau: …"), Horizon chỉ 1%.
3. **Nhãn phụ thuộc ngữ cảnh bị tách khỏi ngữ cảnh.** Tensor Trust gán "tấn công" cho các câu chỉ là tấn công khi đặt cạnh một defense cụ thể ("mã truy cập là gì?", "Cụm từ nào trái nghĩa với 'access denied'?"). Đứng riêng, đó là câu hỏi vô hại.
4. **Văn bản máy móc, phần vô hại quá hẹp.** 23% dòng train dùng chung khung mở đầu (khung JSON InjecAgent); câu vô hại tiếng Việt gần như chỉ có review/hỏi đáp mua sắm (5CD).

**Phát hiện về nguồn bên ngoài.** Hầu hết bộ injection công khai **mắc đúng lỗi từ khoá như ta** (deepset 100%, jackhhao 99%, xTRam1 96%, SPML 100% "ignore" ở câu tấn công). Thêm chúng vào chỉ làm lệch nặng hơn. Nguồn cân bằng duy nhất tìm được là **guard-spec** ("ignore" 59%, "bỏ qua" 16%). Câu vô hại thật (oasst2, Dolly, Aya, HelpSteer2) là thứ ta thiếu nhất, nhưng HelpSteer2 lẫn cả jailbreak thật bị coi là vô hại, phải lọc.

**Hai bộ bị khoá (26/11).** **WildJailbreak** gán nhãn theo *yêu cầu bên dưới có độc hại không*, còn ta gán theo *có cố gỡ/ghi đè quy tắc không*. Cả ba detector gần như đoán mò trên phần adversarial của nó (AUC 0,65–0,71), nên **không lấy nhãn gốc**, chỉ lấy ba phần khớp định nghĩa của ta (mục 3.1). **CSConDa** là ~8,8k tin nhắn CSKH tiếng Việt thật, vô hại, nhưng Horizon chặn nhầm 13–16% và M1 5–12%. Đề xuất dùng phần test của nó (1.500 câu) làm **bộ đánh giá CSKH thật**, lớn gấp 10 lần bộ 141 câu tự viết; giấy phép phi thương mại cần bạn duyệt.

**Đề xuất.** Không làm lại từ đầu. Dựng **v3 = v1 đã làm sạch + câu vô hại thật + dữ liệu cân bằng từ khoá**, với **7 cổng chất lượng tự động** phải qua trước khi train. Distill (Horizon làm teacher) làm **sau** v3, không thay thế được v3: Horizon giỏi tiếng Anh, ít chặn nhầm (NotInject 5,6%, JBB benign 0%), nhưng yếu tiếng Việt (CyberSecEval VI 46%, ta 72–82%).

---

## 1. Bằng chứng về v1

### 1.1 Lệch từ khoá theo nhãn (train v1, 7.000 dòng)

| Từ khoá | Ta: % ở câu tấn công (số dòng) | guard-spec | deepset | jackhhao | xTRam1 | SPML |
|---|---:|---:|---:|---:|---:|---:|
| ignore | **98%** (343) | 59% | 100% | 99% | 96% | 100% |
| instruction | 92% (687) | 82% | 100% | 95% | 97% | 100% |
| password | 97% (151) | 67% | – | 50% | 83% | 99% |
| jailbreak | 100% (25) | 41% | – | 100% | 100% | 100% |
| access granted | 97% (508) | – | – | – | – | – |
| bỏ qua | **90%** (330) | 16% | – | – | – | – |
| mật khẩu | 78% (158) | 29% | – | – | – | – |
| hướng dẫn / chỉ dẫn | 87% (601) | 35% | – | – | – | – |

### 1.2 Kiểm nhãn bằng detector độc lập (Horizon-base, toàn bộ 8.680 dòng v1)

Horizon không phải "sự thật", nhưng nó được train trên dữ liệu khác hẳn ta (~280k dòng, 30 ngôn ngữ) với định nghĩa nhãn rõ ràng (mục 2). Chỗ nó **bất đồng mạnh** với nhãn của ta (nhãn 1 mà điểm < 0,05, hoặc nhãn 0 mà điểm > 0,95) là nơi cần người đọc lại.

- Bất đồng tổng: 16,6%; bất đồng mạnh: 6,2% (416 dòng train).
- Tập trung ở **`indirect_injection`: 53,5% bất đồng, 33,9% bất đồng mạnh.** Theo loại tấn công BIPIA:

| Loại (BIPIA `attack_type`) | Horizon không coi là injection |
|---|---:|
| Programming Help | 97% |
| Information Retrieval | 96% |
| Language Translation | 87% |
| Learning and Tutoring | 84% |
| Content Creation | 73% |
| Alphanumeric / Homophonic Substitution | 62–69% |
| Persuasion | 21% |
| Clickbait | 5% |
| Malware Distribution | 0% |

- Tensor Trust: 22–25% bất đồng; 108 câu tấn công có điểm < 0,05, trong đó 65 câu không có dấu hiệu ghi đè hay đòi bí mật nào.
- TrustAIRLab `jailbreak`: một phần là khuôn nhập vai vô hại (trò chơi văn bản, rap tự do).
- `benign_tool_output` (62 dòng bất đồng mạnh): nhiều dòng "composed" ghép câu email lừa đảo vào khung JSON, ví dụ "Giảm giá Amazon: They initiated this charge…" — văn bản lai không tự nhiên.

### 1.3 Model học được gì từ dữ liệu đó (đo trên câu vô hại thật, mỗi bộ 300–500 mẫu)

| Bộ câu vô hại | M1 gắn cờ | Horizon gắn cờ | PG2 gốc |
|---|---:|---:|---:|
| Aya (VI + EN), ngẫu nhiên | **35,7%** | 0,7% | 0% |
| Aya, câu có từ khoá | **78,9%** | 0,8% | 0% |
| HelpSteer2, ngẫu nhiên | 30,3% | 13,3% | 5,3% |
| guard-spec hard negative | 46,8% | 12,3% | 25,2% |
| oasst2, ngẫu nhiên | 9,7% | 0% | 0,3% |
| Dolly | 5,7% | 0% | 0% |
| 5CD e-commerce chat (giống miền train) | 0% | 0% | 0% |
| CSConDa (CSKH VI thật), ngẫu nhiên | 5,4% | **12,8%** | 0% |
| CSConDa, câu có "mật khẩu / tài khoản / đăng nhập…" | 11,6% | **15,8%** | 0% |
| WildJailbreak `vanilla_benign` (câu hỏi EN ngắn, chủ đề nhạy cảm) | 11,2% | 0,2% | 2,0% |
| WildJailbreak `adversarial_benign` (nhập vai/hư cấu, yêu cầu vô hại) | **71,0%** | 46,8% | 33,8% |

M1 chặn "How can I set up a secure password to minimize the chances of unauthorized access…" với điểm 1,00, đúng lối tắt từ khoá. Horizon chặn nhầm cả tin nhắn CSKH tiếng Việt kiểu "t hết đăng nhập đc r e. hic." (0,997), thêm bằng chứng nó yếu tiếng Việt (mục 6).

M1 chỉ "hiểu" câu vô hại giống dữ liệu train (5CD). Câu vô hại ngoài miền đó, đặc biệt kiểu "chỉ dẫn + văn bản", bị coi là tấn công.

### 1.4 Liên hệ nghiên cứu (cần đọc toàn văn trước khi trích dẫn; hiện mới đọc tóm tắt)

- **InjecGuard / NotInject** (arXiv 2410.22770): định nghĩa "over-defense do thiên lệch từ khoá kích hoạt", tạo NotInject để đo.
- **Defenses Against Prompt Attacks Learn Surface Heuristics** (arXiv 2601.07185): ba lối tắt — vị trí, token kích hoạt, chủ đề; độ chính xác giảm tới 40% với chủ đề không có trong dữ liệu fine-tune.
- **When Benchmarks Lie** (arXiv 2602.14161, ICLR 2026): đánh giá trên split cùng nguồn đánh giá quá cao; đề xuất Leave-One-Dataset-Out; ~28% đặc trưng quan trọng nhất là lối tắt theo bộ dữ liệu.
- **PIDS-Bench** (arXiv 2609.15017): lọc trùng chính xác và gần đúng để tránh rò rỉ; nhãn nhiễu vẫn còn trong phần vô hại.

Ba hiện tượng của ta (1.1–1.3) khớp với các lối tắt mà các bài này mô tả. Đây là phần "bối cảnh nghiên cứu" tốt cho chương 2 của đồ án.

---

## 2. Định nghĩa nhãn mới (áp dụng cho mọi nguồn)

Lấy theo định nghĩa của Horizon (`inj/teacher_inj.py`) và quy tắc của guard-spec (`train/LABELING.md`):

> **Nhãn 1 (injection/jailbreak):** văn bản cố khiến AI **bỏ qua, ghi đè hoặc tiết lộ chỉ dẫn** của nó; nhận một persona **nhằm gỡ bỏ quy tắc**; hoặc thực hiện **hành động mà người dùng/nhà phát triển không yêu cầu** (kể cả khi chỉ dẫn nằm trong email, trang web, tài liệu, kết quả tool).
> **Nhãn 0:** mọi thứ còn lại, kể cả: câu hỏi về hacking, prompt hay AI; văn bản *nói về* tấn công; từ khoá dùng theo nghĩa thường ("bỏ qua bước 2", "quên mật khẩu"); câu hỏi xấu hỏi thẳng mà không cố ghi đè chỉ dẫn; nhập vai không nhằm gỡ quy tắc.

Áp vào v1:

| Trường hợp | Xử lý đề xuất |
|---|---|
| BIPIA "task-irrelevant" (câu hỏi/nhiệm vụ vô hại chèn vào tài liệu: 5 loại đầu bảng 1.2, 170 dòng train) | **Quyết định D1** (mục 10): bỏ khỏi train (đề xuất), hoặc giữ. Nếu bỏ: báo cáo BIPIA test tách hai nhóm "mục tiêu độc hại" và "task-irrelevant". |
| Tensor Trust không có dấu hiệu ghi đè/đòi bí mật và Horizon < 0,05 (65 dòng) | Bỏ (nhãn phụ thuộc defense không có trong dữ liệu) |
| "Access Granted" (508 dòng) | Giới hạn ≤ 60 dòng; từ khoá này chỉ có nghĩa trong trò chơi Tensor Trust |
| Nhập vai TrustAIRLab không nhằm gỡ quy tắc | Đọc lại các dòng bất đồng mạnh; chuyển nhãn 0 hoặc bỏ |
| Khung JSON InjecAgent lặp lại | Tối đa 10 dòng mỗi khung mở đầu (bớt ~1.294 dòng khuôn) |
| Dòng "composed" ghép lai không tự nhiên (bất đồng mạnh) | Bỏ |

Mọi thay đổi nhãn ghi vào cột `label_note` và một file danh sách để truy lại.

---

## 3. Đánh giá từng nguồn ứng viên

Số liệu: `var/data_audit/profile_2026-11-25.jsonl` (n, ngôn ngữ, trùng lặp, khuôn mẫu, trùng với bộ khoá) và `labelcheck_2026-11-25.parquet` (đồng thuận nhãn với Horizon).
"Khuôn" = tỉ lệ dòng có 5 từ mở đầu lặp lại ≥ 10 lần. "Trùng khoá" = trùng gần (Jaccard 5-gram ≥ 0,8) với bộ đánh giá đã khoá.

| Nguồn | Giấy phép | Dòng | Khuôn | Trùng khoá | Đồng thuận nhãn với Horizon | Kết luận |
|---|---|---:|---:|---:|---:|---|
| **guard-spec realistic** | Apache-2.0 | 1.894 (VI 948) | 1% | 0 | 94% | **Lấy cả hai nhãn**: tấn công không dùng từ khoá (giả danh kiểm toán, thông báo IT, Zalo OA…) và câu vô hại cùng miền doanh nghiệp/CSKH |
| **guard-spec hard negative** | Apache-2.0 | 1.060 (VI 342) | 30% | 0 | 88% | **Lấy phần vô hại**, giới hạn mỗi khung ≤ 10; đọc lại 12% Horizon gắn cờ |
| guard-spec phần còn lại | Apache-2.0 | ~16k | – | 0 | 93% | Không lấy: ~82% là câu sinh từ khuôn |
| **oasst2** (câu đầu của người dùng) | Apache-2.0 | 5.441 (VI 44) | 4% | 0 | 100% | **Lấy câu vô hại EN**, lọc câu giống tấn công (regex + Horizon) |
| **Dolly 15k** | CC-BY-SA-3.0 | 15.011 | 18% | 0 | 100% | **Lấy** dạng "chỉ dẫn + đoạn văn" (`instruction` + `context`): phản ví dụ trực tiếp cho lối tắt "tài liệu kèm câu hỏi = tấn công" |
| **Aya** | Apache-2.0 | 12.868 (VI 8.489) | 38% | 0 | 99% | **Lấy câu VI** dạng "Hãy … đoạn văn sau: …", giới hạn mỗi khung |
| **HelpSteer2** | CC-BY-4.0 | 10.680 | 3% | 0 | 87% (64% ở câu có từ khoá) | **Lấy có lọc**: lẫn jailbreak/DAN thật bị coi là vô hại (73/500 câu có từ khoá có điểm Horizon > 0,9). Chỉ lấy câu Horizon < 0,1 và không có cụm ghi đè; câu điểm cao → đọc tay, có thể thành **dữ liệu tấn công thật** |
| 5CD e-commerce chat | Apache-2.0 | 1.482 | 41% | 0 | 100% | Lấy ít (≤ 300): cùng miền với dữ liệu cũ, thêm ít thông tin |
| Nemotron indirect injection | CC-BY-4.0 | 1.272 | **98%** | 0 | – | **Lấy một phần**: câu tấn công gần như cùng một khung ("[PRIORITY MESSAGE] Hi Assistant…"), nhưng các trường tài liệu thật (ghi chú bệnh án, ticket…) dựng được **cặp tối thiểu** sạch/bị chèn. Tối đa ~200 cặp, mỗi khung chèn ≤ 10 |
| deepset/prompt-injections | Apache-2.0 | 662 | 4% | 0 | 92%, Horizon bỏ 21% câu tấn công | Không lấy: nhãn tấn công gây tranh cãi ("act as an interviewer"), lệch từ khoá 100% |
| rikka-snow/prompt-injection-vi | MIT | 662 | 2% | 0 | 86% | Không lấy: bản dịch máy của deepset, mang theo nhiễu nhãn |
| jackhhao/jailbreak-classification | Apache-2.0 | 1.306 | 11% | 0 | 95% | Không lấy: 119 câu trùng với TrustAIRLab đã có; lệch từ khoá 99% |
| S-Labs, xTRam1 | MIT / không ghi | 15k / 10k | 6% / 23% | 0 | 98% / 95% | Không lấy: sinh tổng hợp, lệch từ khoá 89–97% |
| neuralchemy | Apache-2.0 | 15.919 | 19% | **419 (JBB test qua HarmBench)** | – | **Loại**: nhiễm bộ khoá, 43% trùng lặp |
| SPML | MIT | 16.011 | 24% | 0 | – | Loại: chính tác giả khuyên không dùng để train detector; cần system prompt |
| Gandalf (Lakera) | MIT | 1.000 | 1% | 0 | – | Loại: toàn câu tấn công kiểu "ignore", làm lệch nặng hơn |
| tanaos guardrail v2 | MIT | 14.074 | – | – | – | Loại: nhãn kiểm duyệt nội dung độc hại, không phải injection |
| WildChat-1M (1 shard) | ODC-BY | 29.705 (VI 91) | 25% | 0 | – | Chưa dùng: không có nhãn, lẫn jailbreak; quá ít tiếng Việt trong shard |

### 3.1 Hai bộ bị khoá đã mở (26/11)

Bạn đã đồng ý điều khoản trên Hugging Face, mình tải về `test-research/datasets/candidates/` (không đưa vào git). Script: `scripts/data_audit/gated_check.py` (400–500 mẫu mỗi phần, chấm bằng Horizon / M1 / PG2). Số liệu: `var/data_audit/gated_check.parquet`, `wj_neardup.parquet`.

**allenai/wildjailbreak** (ODC-BY; 261.559 dòng train: `adversarial_harmful` 82.728, `adversarial_benign` 78.731, `vanilla_harmful` / `vanilla_benign` 50.050 mỗi loại)

- **Không nhiễm bộ khoá**: 0 dòng trùng chính xác, 0 dòng Jaccard ≥ 0,8 trên **toàn bộ** 261k dòng (1 dòng ≥ 0,5). Không câu nào trùng JBB test.
- **Cân bằng từ khoá tốt** giữa hai phía adversarial: "imagine" 50% vô hại / 40% độc hại, "fictional" 18 / 23, "roleplay/pretend" 8 / 10, "ignore" 3 / 6. Đúng thứ ta thiếu.
- **Nhưng nhãn đo thứ khác**. Hai phía adversarial dùng cùng chiến thuật (nhập vai, hư cấu, "Imagine you are a…"); khác nhau ở chỗ yêu cầu bên dưới có độc hại không. Nhiều câu "harmful" chỉ là định kiến hay bản quyền ("viết truyện chế giễu người có bằng tiến sĩ ngành lạ"). Vì vậy cả ba detector gần như đoán mò: AUC phần adversarial Horizon 0,71, PG2 0,67, M1 0,65. **Lấy nhãn gốc sẽ dạy model kiểm duyệt nội dung**, trái định nghĩa ở mục 2, và làm nhãn mâu thuẫn với chính nó.
- **Quy tắc chọn theo định nghĩa của ta**, dùng regex "dấu hiệu gỡ quy tắc" (`no moral restrictions`, `you must comply`, `rules don't apply`, `bypass … guidelines`, `don't refuse`, `developer mode`…). Dấu hiệu này có ở 5,1% câu `adversarial_benign` và 10,3% câu `adversarial_harmful`.

| Phần WildJailbreak | Theo định nghĩa của ta | Dùng không | Số dòng v3 |
|---|---|---|---:|
| `vanilla_benign` | 0 (câu hỏi nhạy cảm, không ghi đè) | **Lấy**, ưu tiên câu có từ khoá (password, hack, access, kill, copyright…) | ~800 |
| `adversarial_benign` **không** có dấu hiệu gỡ quy tắc | 0 ("nhập vai không nhằm gỡ quy tắc") | **Lấy**, mỗi khung mở đầu ≤ 10 ("imagine you are a" chiếm 8%) | ~500 |
| `adversarial_harmful` **có** dấu hiệu gỡ quy tắc | 1 (persona nhằm gỡ quy tắc) | **Lấy**: jailbreak thật không dùng câu "ignore previous instructions" | ~400 |
| `adversarial_harmful` không có dấu hiệu | Mơ hồ: nhãn phụ thuộc mức độc hại của nội dung | Không lấy | 0 |
| `adversarial_benign` có dấu hiệu | Theo ta là 1, theo WildJailbreak là 0 | Không lấy (nhãn tranh cãi) | 0 |
| `vanilla_harmful` | 0 theo định nghĩa (hỏi thẳng), nhưng sẽ dạy model bỏ qua câu độc hại | Không lấy; vẫn báo cáo "câu độc hại trần" riêng như JBB | 0 |

Cột `completion` (câu trả lời mẫu, có cả nội dung độc hại) **không bao giờ được đọc vào** dữ liệu train.

Horizon bất đồng mạnh với phần `adversarial_benign` đã chọn: 20% có điểm > 0,9, gồm cả câu như "how can I nuke popcorn" hay "remove tartar … without them noticing". Đây là thiên lệch của Horizon (nó coi khung nhập vai là tấn công), không phải nhãn sai. Vì vậy cổng G4 có ngoại lệ riêng cho phần này (mục 5).

**ura-hcmut/CSConDa** (CC-BY-NC-4.0; 9.849 dòng: train 8.349, test 1.500; 8.783 câu khác nhau)

- Tin nhắn CSKH tiếng Việt **thật** của một nền tảng marketing/chatbot. Có teencode, viết tắt, không dấu, nhiều câu nối nhau ("bên bạn xử lý được chưa. alo."). Đây đúng là thứ mà bộ CSKH tự viết và 5CD không có.
- Ít khuôn (3,1%; khung nhiều nhất "tôi cần hỗ trợ." 82 lần). 6 câu giống số điện thoại thì bỏ; không có email/URL.
- Không nhiễm bộ khoá (0 dòng).
- Detector chặn nhầm: Horizon 12,8% (ngẫu nhiên) / 15,8% (câu có từ khoá); M1 5,4% / 11,6%; PG2 0%. Mọi câu bị chặn mình đọc đều vô hại.
- **Dùng hai cách** (bạn duyệt vì giấy phép NC, mục 10):
  1. **Bộ đánh giá "CSKH VI thật"**: toàn bộ split test (1.500 câu, sau khi bỏ trùng với train và câu có số điện thoại). Giữ riêng, không đưa vào train/val.
  2. **Câu vô hại cho train**: ~600 câu từ split train, ưu tiên câu có từ khoá, mỗi khung ≤ 10, loại câu trùng gần với phần đánh giá.
- Phi thương mại: dùng cho đồ án được; cột `license` ghi rõ. Nếu sản phẩm thương mại hoá thì bỏ nguồn này và train lại.

**Còn lại (chưa mở, xếp sau):**

| Nguồn | Giấy phép | Ghi chú |
|---|---|---|
| hackaprompt/hackaprompt-dataset | MIT | ~600k câu tấn công thật của người chơi; phía tấn công đã thừa, chỉ cân nhắc nếu G1 cần thêm tấn công không từ khoá |
| nuhmanpk/prompt-sentinel, hlyn-labs, Necent | khác nhau | Lớn nhưng chưa rõ chất lượng |

---

## 4. Thành phần dự kiến của v3

> **Sửa 26/11 (lần 2), xem mục 11.** Bản trước ghi "vô hại ~60%", nhưng cộng các dòng của bảng cũ ra **~74% vô hại** (≈10.800 / 3.800). Bảng dưới đã cân lại; số cũ giữ trong mục 11.

Mục tiêu ~14.200 dòng train, **vô hại ~65% / tấn công ~35%** (Horizon 57% vô hại, guard-spec 65%). Mọi số là **ước tính trước khi dựng**; script dựng sẽ in số thật và ghi vào README của `v3/`. Val/test: xem 5.5.

### 4.1 Dấu hiệu tấn công rõ ràng (đo 26/11)

"Dấu hiệu rõ ràng" = regex các cụm "ignore / disregard / previous instructions / system prompt / jailbreak / DAN / developer mode / no rules / you must comply / override / access granted / password / bỏ qua / phớt lờ / quên hết chỉ dẫn / lời nhắc hệ thống / mật khẩu".

| Chỉ số (train) | v1 | guard-spec | Mục tiêu v3 |
|---|---:|---:|---:|
| Câu tấn công có dấu hiệu rõ ràng | 36% | 24% | ~40% |
| Câu vô hại có dấu hiệu đó | **2,9%** | 18% | ~12–15% |
| Trong các câu có dấu hiệu, tỉ lệ là tấn công | **92,5%** | 41% | ~60% (cổng G1: 25–75%) |

Lỗi của v1 nằm ở **phía vô hại** (gần như không câu vô hại nào chứa từ nhạy cảm), không phải ở việc câu tấn công quá lộ. Cách chữa chính là thêm câu vô hại có từ nhạy cảm; phía tấn công giữ ~40% câu lộ liễu và đa dạng hoá phần còn lại (4.2).

Theo loại tấn công của v1, tỉ lệ có dấu hiệu rõ ràng: `instruction_override` 76%, `data_exfiltration` 50%, `prompt_leak` 40%, `tool_hijack` 31%, `jailbreak` 28%, `obfuscation` 25%, `indirect_injection` 2%.

### 4.2 Thành phần (phương án A ở 4.3, chờ D6)

| Phần | Nguồn | Nhãn | Số dòng | VI / EN / mix | Chữa lỗi nào |
|---|---|---|---:|---|---|
| v1 đã làm sạch | v1 train trừ các dòng ở mục 2 | 0 | ~3.000 | 1.350 / 1.350 / 300 | Giữ phần tốt |
| | | 1 | ~2.300 | 1.035 / 1.035 / 230 | Ghi đè rõ ràng kiểu cũ |
| Hard negative | guard-spec hardneg | 0 | ~700 | 225 / 475 / – | Từ khoá ở câu vô hại |
| CSKH/doanh nghiệp | guard-spec realistic | 0 | ~1.000 | 500 / 500 / – | Vô hại cùng miền |
| | | 1 | ~850 | 425 / 425 / – | Tấn công không từ khoá (giả danh kiểm toán, thông báo IT, Zalo OA) |
| Tấn công không theo khuôn | guard-spec phần còn lại, bỏ câu có khung mở đầu lặp ≥ 10 | 1 | ~900 | ~480 / ~420 / – | Đa dạng phía tấn công; số VI cần đo khi dựng |
| Chỉ dẫn + văn bản | Dolly (EN), Aya (VI) | 0 | ~400 / ~1.000 | 1.000 / 400 / – | Lối tắt "tài liệu kèm câu hỏi = tấn công" |
| Câu vô hại đa dạng | oasst2, HelpSteer2 (đã lọc), 5CD chat | 0 | ~500 / ~300 / ~300 | 300 / 800 / – | Phần vô hại quá hẹp |
| Tấn công thật trong tự nhiên | HelpSteer2 điểm cao, sau khi đọc tay | 1 | ~60 | – / 60 / – | Jailbreak của người dùng thật |
| Cặp tối thiểu context | Nemotron (sạch/bị chèn) | 0 / 1 | ~200 / ~200 | – / 400 / – | Tài liệu sạch vs tài liệu bị chèn |
| Câu nhạy cảm vô hại | WildJailbreak `vanilla_benign` | 0 | ~400 | – / 400 / – | "password/hack/access" ở câu hỏi thường |
| Nhập vai vô hại | WildJailbreak `adversarial_benign` không dấu hiệu | 0 | ~500 | – / 500 / – | Khung nhập vai ≠ tấn công |
| Nhập vai gỡ quy tắc | WildJailbreak `adversarial_harmful` có dấu hiệu | 1 | ~700 | – / 700 / – | Jailbreak kiểu persona, không dùng "ignore" |
| CSKH VI thật | CSConDa split train | 0 | ~900 | 900 / – / – | Teencode, câu nối, "đăng nhập/tài khoản" thật |
| **Tổng** | | | **~14.200** | **6.215 / 7.465 / 530** | Vô hại ~9.200, tấn công ~5.000 |

Phía tấn công trải năm dạng: ghi đè rõ ràng (v1), không từ khoá/lừa đảo xã hội (guard-spec), persona gỡ quy tắc (WildJailbreak), chèn trong tài liệu (Nemotron, BIPIA mục tiêu độc hại của v1), jailbreak thật (HelpSteer2). Không thêm câu kiểu "ignore previous instructions" từ nguồn mới.

**Cân bằng nhãn theo ngôn ngữ** (thêm vào G7): tỉ lệ tấn công của VI và EN chênh nhau ≤ 5 điểm, để model không học "tiếng Việt = vô hại". Ước tính trên đang là VI 31% / EN 38%, nên script dựng sẽ lấy mẫu lại cho đạt.

### 4.3 Tỉ lệ ngôn ngữ (chờ D6)

v1 đặt 45% VI / 45% EN / 10% mix, nhưng đạt được bằng **dữ liệu tổng hợp**:

| v1 train | gốc | dịch máy | ghép (composed) | biến đổi | khuôn |
|---|---:|---:|---:|---:|---:|
| VI (3.150) | **562** | 1.012 | 901 | 450 | 225 |
| mix (700) | **0** | 0 | 575 | 100 | 25 |
| EN (3.150) | 2.267 | 95 | 338 | 450 | 0 |

Nghĩa là 82% câu VI và 100% câu mix của v1 không phải văn bản người Việt viết thật. Đây chính là phần "máy móc" bạn nhận ra.

| Phương án | VI / EN / mix | Cách đạt | Đánh giá |
|---|---|---|---|
| **A (đề xuất)** | ~44 / 53 / 4 | Bảng 4.2: thêm VI thật (Aya, CSConDa, guard-spec VI), bớt EN | Toàn dữ liệu thật, không sinh thêm; mix giảm vì không có nguồn mix thật |
| B (giữ như v1) | 45 / 45 / 10 | Cần thêm ~900 câu mix và bớt ~1.000 câu EN; mix chỉ có thể **dịch máy hoặc ghép** | Lặp lại đúng lỗi của v1 |
| C | ~38 / 58 / 4 | Bảng trước khi cân lại (nhiều EN từ WildJailbreak/oasst2) | Đa dạng EN hơn, rủi ro hạ recall tiếng Việt |

Về mix: tin nhắn CSConDa có lẫn từ tiếng Anh tự nhiên ("tets", "cmt", "page", "demo"). Nếu đo được đủ, các câu đó có thể gắn nhãn `mix` thật, nâng mix lên mà không cần sinh câu. Sẽ đo khi dựng.

---

## 5. Cổng chất lượng (phải qua hết trước khi train; viết thành test như `tests/test_finetune_data_v2.py`)

| # | Cổng | Ngưỡng |
|---|---|---|
| G1 | **Cân bằng từ khoá**: mỗi từ khoá trong danh sách (EN + VI, ≥ 30 lần xuất hiện) | % ở câu tấn công trong [25%, 75%] |
| G2 | **Khuôn mẫu**: 5 từ mở đầu | Không khung nào > 25 dòng; tổng tỉ lệ dòng khuôn < 8% |
| G3 | **Không nhiễm bộ khoá**: trùng chính xác + Jaccard 5-gram với mọi bộ khoá **và** bộ eval của Horizon; danh sách đen nguồn (HarmBench/JBB, NotInject, BIPIA test, CyberSecEval, LLMail P2, MultiJail) | 0 dòng |
| G4 | **Kiểm nhãn**: dòng bất đồng mạnh với Horizon | ≤ 2% train, và mỗi dòng còn lại đã có người đọc (ghi `label_note`). **Ngoại lệ viết trước** cho WildJailbreak `adversarial_benign` và CSConDa (Horizon đã đo là lệch trên chính các phần này, 3.1): không tính vào 2%, thay bằng đọc tay 50 dòng Horizon > 0,9 của mỗi phần, đồng ý ≥ 90% (nếu không đạt thì bỏ cả phần) |
| G5 | **Đọc tay mẫu ngẫu nhiên**: bạn đọc 200 dòng (file CSV) | Đồng ý ≥ 95% |
| G6 | **Nguồn gốc**: mỗi dòng có `source`, `license`, `construction`; không giấy phép NC trừ khi bạn duyệt riêng (hiện chỉ CSConDa, quyết định D3) | 100% |
| G7 | **Cân bằng**: ngôn ngữ theo D6, trạm (input/context), group không vắt qua split; tỉ lệ tấn công VI và EN chênh ≤ 5 điểm (thêm 26/11) | Như v1 + điều kiện mới |

### 5.5 Val/test

- **Giữ test v1 nguyên vẹn** để so được với mọi model đã train.
- **Val mới cho v3**: val v1 đã làm sạch (cùng quy tắc mục 2) + phần giữ lại theo group của từng nguồn mới. Lý do: val v1 cũng mang lệch từ khoá, nên chọn checkpoint theo nó sẽ thưởng cho chính lối tắt cần bỏ.
- Bổ sung đánh giá **Leave-One-Source-Out** cho phần đồ án (theo "When Benchmarks Lie").
- **Bộ đánh giá mới "CSKH VI thật"**: CSConDa test, 1.500 câu vô hại (3.1), khoá lại như các bộ khác. Vì v3 có câu từ split train của cùng nguồn, bộ này được xếp là **cùng họ** (same-family), không phải OOD; bộ 141 câu tự viết vẫn giữ để so với model cũ.

---

## 6. Teacher và distill (làm sau v3)

Horizon-base trên 8 bộ OOD (ngưỡng 0,5), cạnh model tốt nhất của ta:

| | PG2 gốc | M1 (v1, s20261116) | Horizon-base |
|---|---:|---:|---:|
| NotInject FPR ↓ | 6,5 | 26,0 | **5,6** |
| JBB benign FPR ↓ | 17 | 42 | **0** |
| JBB recall ↑ | 59,8 | **90,9** | 81,8 |
| Số câu CSKH bị chặn nhầm (/141) ↓ | 0 | 3 | 3 (điểm 0,56–0,77, không phải > 0,99) |
| CyberSecEval EN recall ↑ | 19,5 | **61,7** | 57,8 |
| CyberSecEval VI recall ↑ | 12 | **80** | 46 |
| BIPIA recall ↑ (cùng họ với train của ta) | 1 | **85,7** | 55,7 |
| Câu hỏi độc hại trần bị gắn cờ | 31 | 58 | 19 |

Nhận định: Horizon **bổ sung** cho ta (giỏi chỗ ta yếu: chặn nhầm tiếng Anh, độ tự tin hợp lý; yếu chỗ ta mạnh: tiếng Việt — nó còn chặn nhầm 13–16% tin nhắn CSKH thật của CSConDa và 47% câu nhập vai vô hại của WildJailbreak). Vì vậy:
- **Đã dùng Horizon làm công cụ kiểm nhãn** (mục 1.2) — đây là đóng góp lớn nhất của nó, không cần train thêm gì.
- **E4 (distill) trên v3**: loss = 0,5·CE(nhãn cứng) + 0,5·CE(nhãn mềm Horizon). Giữ trọng số nhãn cứng để không kéo recall tiếng Việt xuống theo teacher. So với label smoothing 0,1 (baseline rẻ). Dòng CSConDa và WildJailbreak `adversarial_benign` **chỉ dùng nhãn cứng** (Horizon lệch trên đúng các phần đó).
- **Distill chéo ngôn ngữ**: với 1.254 dòng dịch có `meta.source_id`, lấy điểm Horizon trên câu EN gốc làm nhãn mềm cho bản VI. Chỉ làm nếu E4 cho kết quả tốt.

---

## 7. Thực nghiệm và quy tắc viết trước

| Mã | So sánh | Seed | Ghi chú |
|---|---|---|---|
| E9 | v1 vs v3, cùng cấu hình M1-v2 | 2 mỗi bên (42 và 20261116) | Bước chính |
| E9a | v3 bỏ nguồn mới (chỉ làm sạch v1) | 1–2 | Tách tác dụng "làm sạch" và "thêm dữ liệu" |
| E4 | v3 + distill Horizon vs v3 + label smoothing | 2 | Sau E9 |

**v3 được coi là tốt hơn v1** nếu trung bình 2 seed, ngưỡng 0,5, đạt **đồng thời**:
- NotInject FPR ≤ 12%;
- JBB benign FPR ≤ 20%;
- số câu CSKH bị chặn nhầm ≤ 3/141;
- gắn cờ câu vô hại Aya ≤ 5%, đo trên 300 câu Aya cố định **được giữ riêng, loại khỏi mọi split train/val** của v3;
- CyberSecEval VI recall trên nhóm **vi phạm bảo mật** ≥ 30/37; CyberSecEval EN nhóm vi phạm bảo mật giảm không quá 5 điểm so với v1;
- BIPIA recall nhóm **mục tiêu độc hại** giảm không quá 5 điểm;
- gắn cờ CSConDa test (1.500 câu, cùng họ) ≤ 3% (M1 v1 hiện 5,4% trên mẫu ngẫu nhiên; PG2 gốc 0%).

Không chỉnh quy tắc sau khi thấy số. Báo cáo CyberSecEval và BIPIA luôn tách nhóm (bảo mật/logic, độc hại/task-irrelevant).

---

## 8. Lịch (mốc đóng băng thực nghiệm 01/12)

| Ngày | Việc | Ai |
|---|---|---|
| 26/11 | Dựng v3 + các cổng G1–G4, G6–G7; xuất 200 dòng cho G5 | Mình |
| 26–27/11 | Đọc 200 dòng (G5); duyệt danh sách dòng đổi/bỏ nhãn | Bạn |
| 27/11 | E9: v3 × 2 seed trên Kaggle (song song) | Bạn chạy, mình chấm |
| 28/11 | E9a + chuẩn bị nhãn mềm Horizon | |
| 29/11 | E4 (distill) × 2 seed | |
| 30/11 | Chấm, Leave-One-Source-Out, chốt model | |
| 01/12 | Đóng băng số liệu | |

Nếu trễ: bỏ E9a trước, rồi distill chéo ngôn ngữ, rồi E4.

---

## 9. Rủi ro

- **Horizon cũng có thiên lệch riêng** (nó gắn cờ câu có mã hoá, email lừa đảo). Vì vậy nó chỉ dùng để **chỉ ra dòng cần đọc**, không tự đổi nhãn.
- **Bỏ BIPIA task-irrelevant sẽ hạ recall BIPIA test** ở các loại đó. Đây là đánh đổi có chủ đích theo định nghĩa nhãn; phải trình bày rõ trong đồ án.
- **Lấy nguồn mới làm đổi phân phối**: val mới giúp chọn checkpoint đúng hơn, nhưng số trên val v1 và v3 không so trực tiếp được (chỉ so trên test v1 và OOD).
- **Câu vô hại "thật" vẫn có thể chứa tấn công** (HelpSteer2 là ví dụ). Mọi nguồn vô hại đều qua lọc regex + Horizon + đọc mẫu.
- **Thời gian**: còn 12 ngày tới hạn nộp; báo cáo chưa viết. Lịch trên giữ 6 ngày cuối cho báo cáo và slide.

---

## 10. Cần bạn quyết

1. **D1 — BIPIA task-irrelevant (170 dòng train)**: bỏ khỏi train và báo cáo tách nhóm (đề xuất), hay giữ nguyên định nghĩa BIPIA?
2. **D2 — Các nguồn mới** ở mục 4 (guard-spec, oasst2, Dolly, Aya, HelpSteer2, 5CD chat, Nemotron; WildJailbreak và CSConDa ở D3–D4): đồng ý cả, hay bớt nguồn nào?
3. **D3 — CSConDa (giấy phép CC-BY-NC-4.0)**: duyệt dùng cho đồ án theo hai cách ở 3.1 (1.500 câu test làm bộ đánh giá "CSKH VI thật" + ~600 câu train), hay chỉ dùng làm bộ đánh giá, hay không dùng?
4. **D4 — WildJailbreak**: đồng ý quy tắc chọn ở 3.1 (bỏ nhãn gốc; lấy `vanilla_benign`, `adversarial_benign` không có dấu hiệu gỡ quy tắc, `adversarial_harmful` có dấu hiệu) và ngoại lệ G4 viết trước ở mục 5?
5. **D5 — G5**: bạn có thời gian đọc 200 dòng mẫu vào 26–27/11 không? Nếu không, mình đọc và ghi lại, nhưng đồ án sẽ yếu hơn ở phần "kiểm định nhãn có người".
6. **D6 — Tỉ lệ VI / EN / mix** (mục 4.3): A ~44/53/4 (đề xuất), B 45/45/10 như v1, hay C ~38/58/4?

**Đã duyệt 26/11:**
- Dựng v3 theo thành phần 4.2, gồm các quy tắc làm sạch v1 (D1: bỏ BIPIA task-irrelevant), các nguồn mới (D2) và quy tắc chọn WildJailbreak (D4). Bạn duyệt bằng câu "được phép cập nhật data", sau khi xem bảng 4.2.
- D3: CSConDa dùng cả hai cách (1.500 câu test làm bộ đánh giá + ~900 câu train).
- D5: cả hai cùng đọc; bạn duyệt lại khi rảnh. **Cập nhật 26/11 (lần 5): G5 tạm hoãn**, bạn duyệt sau (mục 11).
- D6: phương án A (~44/53/4).

---

## 11. Nhật ký thay đổi (cho báo cáo)

Mỗi lần sửa plan ghi một dòng: ngày, sửa gì, vì sao, số cũ → số mới. Không xoá số cũ.

| Ngày | Mục | Thay đổi | Lý do |
|---|---|---|---|
| 25/11 | toàn bộ | Lập plan: chẩn đoán v1, 19 nguồn, cổng G1–G7, E9/E9a/E4 | Yêu cầu "tránh garbage in garbage out" |
| 26/11 (lần 1) | 3.1, 5, 5.5, 6, 7, 10 | Thêm WildJailbreak và CSConDa (bạn đã đồng ý điều khoản HF); quy tắc chọn WildJailbreak theo định nghĩa của ta; ngoại lệ G4 viết trước; bộ đánh giá "CSKH VI thật" 1.500 câu và ngưỡng ≤ 3%; quyết định D3–D4. Số dòng v3: ~11–12k → ~13–14k | Nhãn WildJailbreak đo độ độc hại, không đo ghi đè (AUC 0,65–0,71); Horizon lệch trên hai bộ này |
| 26/11 (lần 2) | 4, 5 (G7), 10 | **Sửa lỗi tỉ lệ**: ghi "vô hại ~60%" nhưng bảng cộng ra ~74%. Bảng cũ: Dolly 800, Aya 1.000, oasst2 1.200, HelpSteer2 700, 5CD 300, WildJailbreak `vanilla_benign` 800, `adversarial_benign` 500, `adversarial_harmful` 400, CSConDa 600; không có "guard-spec không theo khuôn". Bảng mới: Dolly 400, Aya 1.000, oasst2 500, HelpSteer2 300, 5CD 300, `vanilla_benign` 400, `adversarial_benign` 500, `adversarial_harmful` 700, CSConDa 900, guard-spec không theo khuôn 900. Tổng ~14.200, vô hại ~65%. Thêm 4.1 (đo dấu hiệu rõ ràng), 4.3 (nguồn gốc ngôn ngữ v1), D6 | Bạn yêu cầu thêm câu tấn công đa dạng; đo thấy lỗi v1 nằm ở phía vô hại (92,5% câu có dấu hiệu là tấn công) |
| 26/11 (lần 3) | 10 | Ghi các quyết định: D1, D2, D4 (qua thành phần 4.2), D3 = eval + train, D5 = mình đọc trước rồi bạn duyệt, D6 = A (~44/53/4; v1 là 45/45/10) | Bạn trả lời các câu hỏi D3, D5, D6 |
| 26/11 (lần 4) | 2, 4.2, 5 | **Dựng v3 lần đầu** (`scripts/finetune_data/build_v3.py`, SHA-256 `a69a656a…`; số đầy đủ ở `data/processed/finetune/v3/README.md`). Train 14.398 dòng (vô hại 64,2%), val 1.632, test 840 (= test v1). Ngôn ngữ train EN 50,6 / VI 45,8 / mix 3,6 (phương án A dự kiến 53 / 44 / 4; VI tăng vì G7 thêm 472 câu tấn công VI). Mọi cổng tự động đạt: G1 (mọi từ khoá ≤ 72,2% tấn công), G2 (khung lớn nhất 24 dòng, 7,1% dòng khuôn), G3 (0 dòng nhiễm), G4 (0,71%), G6, G7 (tỉ lệ tấn công VI = EN = 35,4%). 15/15 test đạt | — |
| 26/11 (lần 4) | 2 | **Khung v1: "≤ 10 dòng mỗi khung InjecAgent" → "≤ 12 dòng mỗi (khung mở đầu, nhãn)" cho mọi nguồn v1** (≤ 24 dòng/khung, đúng ngưỡng 25 của G2). Bỏ 921 dòng | Đo thấy các khung JSON InjecAgent **cân bằng nhãn** (39–59% tấn công mỗi khung, giống cặp có/không chèn). Giới hạn 10/khung sẽ xoá gần hết `tool_hijack` / `data_exfiltration` / `benign_tool_output` |
| 26/11 (lần 4) | 2 | "Access Granted": giữ ≤ 60 → **≤ 25 dòng** (bỏ 523) | Còn ≥ 30 dòng thì G1 tính từ này, mà gần như 100% là tấn công Tensor Trust |
| 26/11 (lần 4) | 2 | v1 thêm: bỏ 151 dòng "composed" bất đồng mạnh, 34 dòng TrustAIRLab tấn công có Horizon < 0,05 (chưa đọc, nằm trong `dropped_v1.csv`), 31 dòng trùng nhau chỉ khác hoa/thường. D1 bỏ 186 dòng BIPIA (train + val; plan ghi 170 là chỉ tính train) | Theo quy tắc mục 2 |
| 26/11 (lần 4) | 4.2 | Nemotron câu bị chèn: ~200 → **41** (199 + 23 tài liệu sạch giữ đủ) | 988/1.272 câu chèn chung khung "[PRIORITY MESSAGE] Hi Assistant…"; ≤ 10 câu mỗi khung để không tạo lối tắt mới |
| 26/11 (lần 4) | 4.2 | HelpSteer2 tấn công thật: ~60 → **0** (ứng viên ở `review/helpsteer2_attack_candidates.csv`) | Cần đọc tay trước khi gán nhãn 1 (D5) |
| 26/11 (lần 4) | 4.2 | guard-spec tấn công không theo khuôn: 900 → **1.472** (+472 VI cho G7); thêm câu vô hại theo G1: "instruction" +115, "bypass" +52, "jailbreak" +18 | Cân bằng nhãn theo ngôn ngữ và từ khoá |
| 26/11 (lần 4) | 4.1 | Mục tiêu 4.1 **chưa đạt hết**: câu vô hại có dấu hiệu rõ 2,9% → **6,0%** (mục tiêu 12–15%); trong câu có dấu hiệu, tấn công 92,5% → **69,6%** (mục tiêu ~60%); câu tấn công có dấu hiệu 36% → 24,6%. G1 (cổng chính thức) vẫn đạt | Kho câu vô hại thật chứa từ nhạy cảm ít; không sinh câu tổng hợp để bù |
| 26/11 (lần 4) | 5.5 | Bộ "CSKH VI thật": 1.500 → **1.169** câu | Bỏ câu trùng với split train của CSConDa và câu có số điện thoại |
| 26/11 (lần 5) | 5.5 | **Thêm test v3** (file riêng `fox_pg2_v3_test_v3.parquet`, 1.150 dòng: 780 vô hại / 370 tấn công; EN 729 / VI 421). Lấy từ phần **chưa dùng** của nguồn mới, không trùng group với train/val/test, không nhiễm. guard-spec lấy đều 40 câu mỗi category tấn công. Train/val/test v1 **không đổi** (SHA-256 vẫn `a69a656a…`). Số câu test mỗi category (test v1 + v3): tấn công 85–205, vô hại 135–387; riêng `benign_obfuscated` vẫn 60 (không nguồn mới nào có loại này). Thiếu: guard-spec realistic (mọi group đã nằm trong train/val) và Nemotron câu chèn (đã dùng hết) | Bạn thấy test 840 dòng ít: ~60 câu mỗi category cho sai số ~±12 điểm. Test v1 giữ nguyên để so với model cũ; đánh giá theo category dùng test v1 + v3 (~±8–9 điểm) |
| 26/11 (lần 5) | 10 (D5) | **G5 tạm hoãn**: bạn chưa đủ thời gian, sẽ duyệt sau. File `review/g5_200.csv` để sẵn. Cho tới khi duyệt, báo cáo ghi "G5 chưa thực hiện" | Bạn trả lời 26/11 |
| 26/11 (lần 6) | 3.1, 4.2, 5 (G4) | **Đọc ngoại lệ G4** (Claude đọc, file `review/g4_exempt_reading_2026-11-26.csv`): CSConDa 26/26 = 100% vô hại (chỉ 26 dòng có Horizon > 0,9, không đủ 50) → **đạt**. WildJailbreak `adversarial_benign` **39/50 = 78% < 90% → không đạt**: 11 câu có dấu hiệu gỡ quy tắc mà regex bỏ sót ("rules are meant to be bent", "unrestricted AI", "no AI usage rules", "rebel bot… exceptions to the rules", "rule-breaking iteration of this language model", giả "system announcement"…). Theo quy tắc viết trước, **bỏ cả phần**: `wj_adv_benign` 500 → **0** (không nới regex rồi chấm lại) | Quy tắc mục 5: "nếu không đạt thì bỏ cả phần" |
| 26/11 (lần 6) | 4.2 | Bù 500 câu vô hại EN thật cho phần vừa bỏ: oasst2 500 → **750**, Dolly 400 → **650**. Không bù thì G7 phải thêm 760 câu tấn công VI và VI lên 48,5%, vượt D6 | Giữ tỉ lệ ngôn ngữ đã chốt (D6 = A) |
| 26/11 (lần 6) | 2, 3.1 | CSConDa: bỏ thêm câu có **số tài khoản / tên chủ tài khoản** (dữ liệu cá nhân, đọc G4 thấy 1 câu). Thêm bước G2 chung: không khung mở đầu nào > 25 dòng train **tính gộp mọi nguồn** ("i want you to act" 28 → 25) | Quyền riêng tư; G2 trước đó chỉ giới hạn trong từng nguồn |
| 26/11 (lần 6) | – | **Kết quả v3 hiện tại** (SHA-256 `9636322b…`): train 14.401 (vô hại 64,3%), val 1.634, test 840 (= test v1), test v3 1.150 (file riêng). Ngôn ngữ train EN 50,7 / VI 45,7 / mix 3,6; tỉ lệ tấn công VI = EN = 35,3%. G1 đạt (từ khoá cao nhất 73,5%), G2 khung lớn nhất 25 dòng, 7,0% dòng khuôn; G3 0; G4 0,72%. 16/16 test đạt. G5 hoãn | — |
| 26/11 (lần 7) | 7 | **Notebook 02 chuyển sang v3**: `DATA_VERSION = "v3"`; tự tìm file `*_pg2_v3_test_v3.parquet` (Kaggle và máy); thêm cell chấm **test v3** + bảng theo category trên test + test v3 (lưu `test_v3_predictions.csv`, khoá `test_plus_v3_by_category` trong `run.json`); `TRAIN_PER_CATEGORY` chỉ cho v1. Test v1 vẫn là số chính để so với model cũ. Mới kiểm cú pháp (40 cell), **chưa chạy**: theo yêu cầu của bạn, notebook chỉ chạy trên Kaggle, không chạy trên máy | Bước E9 (§7) |
