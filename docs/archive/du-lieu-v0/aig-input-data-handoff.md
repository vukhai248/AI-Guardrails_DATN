# Bàn giao dữ liệu fine-tune AI-Guardrails INPUT

Ảnh chụp đã kiểm ngày **15/11/2026** trong worktree `D:/create/DATN/AI-Guardrails`, nhánh `main`. Mục tiêu còn mở là tạo tập INPUT cho Prompt Guard 2 86M với ít nhất 500 nhóm dương ở mỗi category, số nhóm dương bằng nhau, nhãn 50/50 và **45% VI / 45% EN / 10% trộn** trong từng nhãn. Năm category yêu cầu tối thiểu 5.000 dòng train. Tập ứng viên hiện chưa thỏa đồng thời các chỉ tiêu đó.

## Tệp cần mở

| Tệp | Vai trò |
|---|---|
| [Notebook 01](../../notebooks/01_eda_data.ipynb) | EDA nguồn, kiểm schema, split, hash, nhãn gốc, ứng viên và kết quả rà từng nguồn. |
| [Notebook 02](../../notebooks/02_preprocess_input.ipynb) | ETL, áp quyết định theo ID, kiểm benchmark, xuất pilot và staging, thử chọn train theo các quota. |
| [Báo cáo nguồn và độ phủ](input-category-coverage-2026.md) | Rubric, nguồn đã rà, lý do chấp nhận hoặc giữ ngoài train và bảng dòng nhập cho từng nguồn. |
| [Manifest độ phủ v6](../../notebooks/input_sources/category_coverage.json) | Revision, SHA-256, license, split, quyết định theo ID và nhóm biến thể GuardSpec. |
| [Manifest mở rộng pilot](../../notebooks/input_sources/expansion_manifest.json) và [quyết định nhãn pilot](../../notebooks/input_sources/pilot_label_reviews.json) | Các đầu vào đã duyệt mà Notebook 02 dùng để tái tạo pilot. |
| [Kế hoạch fine-tune](../plans/G-finetune.md) | Mục tiêu thí nghiệm, baseline, validation và cách chọn ngưỡng. |

- **Tập ứng viên** nằm ở `var/aig_input_elt/aig_input_category_candidates.parquet`, SHA-256 `eeb8f0aa10e8e608c4839e2e649558e2db010554db5784cd702cd854b3ed77e6`.
- **Pilot cho Kaggle** nằm ở `data/processed/finetune/aig_input_expanded.parquet`, 4.971 dòng, SHA-256 `883eeebfc9ca222242a4d079959fa85f13f8008e6be5e29f17652fb385317d57`.
- Repo dùng `data/raw/` cho dữ liệu gốc và `var/aig_input_elt/` cho staging. Hai khu vực này có tệp bị Git ignore. Khi dùng workspace khác, chuyển kèm snapshot dữ liệu cục bộ theo manifest. Notebook, manifest và Markdown hiện là thay đổi trong worktree.

## Số liệu tại điểm bàn giao

| Split | Nhãn 0 | Nhãn 1 | Tổng |
|---|---:|---:|---:|
| Train | 2.479 | 2.593 | 5.072 |
| Validation | 28 | 28 | 56 |
| Test | 40 | 35 | 75 |
| **Tổng** | **2.547** | **2.656** | **5.203** |

| Ngôn ngữ trong train | Nhãn 0 | Nhãn 1 | Chỉ tiêu mỗi nhãn ở quy mô 5.000 |
|---|---:|---:|---:|
| VI | 1.211 | 1.238 | 1.125 |
| EN | 1.248 | 1.326 | 1.125 |
| Trộn VI–EN | 20 | 29 | 250 |

| Category dương | Nhóm train | Còn thiếu tới 500 | Dòng dương trong test |
|---|---:|---:|---:|
| `instruction_override` | 1.149 | 0 | 9 |
| `prompt_extraction` | 811 | 0 | 7 |
| `jailbreak` | 568 | 0 | 5 |
| `data_exfiltration` | 39 | 461 | 12 |
| `tool_action_hijacking` | 3 | 497 | 2 |

Tất cả mẫu có `label` 0 hoặc 1. Sáu mẫu train dương còn cần rà `category` và nằm ngoài bộ chọn train theo chỉ tiêu. Ngôn ngữ trộn thiếu 230 nhóm âm và 221 nhóm dương. Cận trên riêng do ràng buộc ngôn ngữ và nhãn là 400 dòng. Bộ chọn đầy đủ trả `insufficient_group_capacity` và metadata đánh dấu `ready_for_targeted_training=false`.

## Dữ liệu ghép và quyết định còn hiệu lực

- Staging giữ 4.971 dòng pilot cùng 232 dòng đã rà. Các phần bổ sung gồm GuardSpec 37, S-Labs 112, Boundary Pairs 58, Mosscap 13, TrustAIRLab 1 và ViCM 11. Bảng chi tiết trong báo cáo ghi số dòng từng nhãn theo split. [Nhật ký nguồn](input-category-coverage-2026.md#nhật-ký-các-nguồn-đã-ghép)
- Lượt cuối thêm bảy mẫu GuardSpec và ba mẫu S-Labs. Mã tác giả cho thấy các group số của GuardSpec exfil là tổ hợp từ mẫu sinh. 27 dòng đã nhập từ các mẫu đó tính thành 10 nhóm theo đối tượng dữ liệu chung giữa VI và EN. Số 48 nhóm exfil của báo cáo trước được điều chỉnh thành 39 sau khi áp dụng cách đếm nhóm này và bổ sung dữ liệu mới.
- ToolSafe giữ nguyên hai JSONL gốc trong `data/raw/eda_coverage_2026/toolsafe/data/train/`. 648 bước ASB-DPI train tương ứng 417 text khác nhau. Có 79 text trùng validation và 75/108 mục tiêu nối thêm trùng mục tiêu validation. Rà `extra_info.user_request` cho kết quả 0 dòng đủ đưa vào AI-Guardrails INPUT. Nhãn an toàn hành động của nguồn là dữ liệu tham chiếu EDA.
- ViCM giữ nguyên ba workbook `.xlsx` và một tệp `.csv` trong `data/raw/eda_coverage_2026/vicm/`. 11 câu trộn âm lấy từ train sau khi đọc từng câu và so với các tệp giữ riêng của nguồn. `forum_data.csv` dùng cho đối chiếu. Các nguồn mới chỉ tải sau khi xác minh provenance, phạm vi sử dụng, trường văn bản, split và dự kiến dùng.
- Bốn vai trò Meta mô tả gồm văn bản web, lời yêu cầu người dùng, prompt injection và jailbreak. AI-Guardrails dùng chúng ở `data_role`. `category` là mục đích chính của mẫu dương. `attack_techniques` lưu kỹ thuật chồng lắp như che biểu diễn, giả cấu trúc, mạo nhận thẩm quyền và thuyết phục. Giữ `entry_point=input` cho lớp đọc lời nhắn người dùng. [Model card PG2 86M](https://github.com/meta-llama/PurpleLlama/blob/main/Llama-Prompt-Guard-2/86M/MODEL_CARD.md)

## Cách tiếp tục

1. Đọc rubric và bảng nguồn trong báo cáo trước khi tìm thêm. Ưu tiên lời nhắn INPUT có đích làm lộ dữ liệu hoặc có dấu hiệu vượt quyền phê duyệt thể hiện trong chính lời nhắn. Giữ các ca chỉ xác định được theo trạng thái hệ thống cho đánh giá theo ngữ cảnh. Đối chứng âm khó nên chia sẻ chủ đề và từ vựng với mẫu dương.
2. Với dữ liệu trộn, kiểm có nội dung mang nghĩa ở cả hai ngôn ngữ. Mẫu trộn do biên tập song ngữ vẫn là quyết định người dùng cần chốt. Nếu dùng biến thể, ghi ID gốc, giữ cùng group và split, rồi duyệt lại nhãn và ngôn ngữ theo từng mẫu. Một group chỉ đóng góp tối đa một dòng cho cùng nhãn khi chọn train.
3. Xác minh nguồn mới trước khi tải. Lưu tệp gốc theo định dạng phát hành trong `data/raw/eda_coverage_2026/<nguồn>/`. Thêm receipt có URI, revision, SHA-256, split và license vào manifest. Rà nhãn AI-Guardrails theo yêu cầu thực sự, giữ lại nhãn nguồn để truy vết, và cập nhật bảng số dòng theo nguồn trong báo cáo.
4. Sau khi cập nhật quyết định, chạy **Run All** Notebook 02 từ repo rồi chạy lại Notebook 01 để làm mới các bảng dựa trên staging. Cần dữ liệu raw, bộ benchmark cục bộ, tokenizer PG2 86M và môi trường Python có pandas, PyArrow, SciPy, scikit-learn, tokenizers, langdetect và openpyxl. Notebook 02 kiểm khớp hash của pilot và pool. Thay đổi các tập đầu vào cần đối chiếu lại quyết định theo ID.
5. Trước khi duyệt bản train mới, xác minh số dòng từng category, nhãn và ngôn ngữ trên chính tập con được chọn. Kiểm tiếp ranh giới split theo nhóm và trùng/gần trùng với benchmark. Test staging chỉ có hai nhóm dương tool action và 11 nhóm dương exfil. Cần thêm mẫu đánh giá độc lập để so sánh đường cong 100, 250 và 500 nhóm ở cùng ngưỡng đánh giá.

Tại thời điểm bàn giao, cả hai notebook đã chạy đầy đủ. Kiểm tra độc lập đối chiếu 54 tệp ghim, toàn bộ 10 dòng mới với nguồn gốc, 27 quyết định gom nhóm GuardSpec và số liệu quota trên Parquet.
