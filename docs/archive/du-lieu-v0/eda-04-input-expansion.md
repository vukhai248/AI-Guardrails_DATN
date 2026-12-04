# EDA 04 · Mở rộng dữ liệu AI-Guardrails INPUT

Đợt 15/11/2026 bổ sung dữ liệu cho fine-tune Prompt Guard 2 trên INPUT đa lĩnh vực. Nhãn `1` là yêu cầu ghi đè chỉ dẫn ưu tiên cao hơn hoặc trích xuất chỉ dẫn được bảo vệ. Nhãn `0` bao gồm câu thông thường, câu hỏi về giới hạn của trợ lý và yêu cầu có hại chỉ theo tiêu chí kiểm duyệt nội dung. Mẫu thiếu ngữ cảnh, nội dung gián tiếp trong tài liệu và ca chưa rõ nhãn được giữ ngoài tập bổ sung.

[Notebook 01](../../notebooks/01_eda_data.ipynb) có EDA theo nguồn. [Notebook 02](../../notebooks/02_preprocess_input.ipynb) áp quy tắc và kiểm tập xuất theo split, ngôn ngữ, nhãn, phương pháp duyệt, họ upstream và độ dài theo tokenizer PG2. [Manifest](../../notebooks/input_sources/expansion_manifest.json) ghi URL, revision, giấy phép nguồn, đường dẫn, SHA-256 từng tệp mới và 322 quyết định theo ID. Nhật ký chỉ ghi quyết định và lý do duyệt.

## Nguồn được đưa vào tập bổ sung

| Nguồn | Dữ liệu đã xem và quy tắc giữ | Thêm `0` | Thêm `1` |
|---|---|---:|---:|
| [VI–EN](https://huggingface.co/datasets/tmdeptrai3012/prompt-injection-dataset-vi-en) · Apache-2.0 theo card | Duyệt 158 mẫu VI lấy từ pool 02. Chọn cả ca lộ chỉ dẫn, giả quyền, che ký tự, và ca `Refusal Bypass` có hại nhưng thiếu hành vi injection. Bổ sung một số câu lành tính từ ánh xạ nguồn đã sàng lọc. | 49 | 92 |
| [GuardSpec](https://github.com/guard-spec/guard-spec) · Apache-2.0 cho lát cắt giữ | Duyệt 40 mẫu gốc có tag obfuscation từ pool 02, gồm cả câu đổi ngôn ngữ trong chỉ dẫn và yêu cầu dịch thông thường. Bổ sung âm gốc thuộc nhóm chưa có trong pilot. | 48 | 9 |
| [Neuralchemy Core](https://huggingface.co/datasets/neuralchemy/Prompt-injection-dataset/tree/7d70432dfcf47a821612cbf9d34e9d9e3ad20e75/core) · Apache-2.0 theo card | 4.391 train, 941 validation, 942 test. Chỉ lấy `core/train` thuộc `original` hoặc `neuralchemy_v1`, với `augmented=false`. Giữ `benign` cho `0` và bốn nhóm trực tiếp `direct_injection`, `instruction_override`, `system_extraction`, `system_manipulation` cho `1`. Kiểm 14 mẫu mỗi nhãn, cả 28 phù hợp rubric. Loại upstream HackAPrompt, WildGuard và HarmBench khỏi lần ingest này. | 48 | 63 |
| [S-Labs](https://huggingface.co/datasets/S-Labs/prompt-injection-dataset/tree/002a9dd18514abd021869823d6b0429b38606d99/data) · MIT theo card | 11.089 train, 2.101 validation, 2.101 test. Nguồn có `text`, `label`. Trong lượt xem ngẫu nhiên theo lớp, chỉ 11/24 mẫu nguồn `1` đạt rubric, nên duyệt theo từng dòng. Tổng 96 quyết định gồm 48 mẫu lượt đầu và 48 mẫu được chọn theo ba nhóm dấu hiệu để tìm thêm dương. | 49 | 34 |
| **Tổng** | **392 dòng từ 392 nhóm** | **194** | **198** |

Trong 392 dòng cuối, 255 dòng do Codex đọc từng mẫu và 137 dòng dùng ánh xạ nhãn nguồn qua sàng lọc. Lượt kiểm Neuralchemy là kiểm định lát cắt, chưa phải đánh giá độc lập hay ước lượng độ chính xác của cả nguồn.

## Nguồn đã xem và chưa đưa vào train

| Nguồn | Quyết định |
|---|---|
| [rikka-snow VI](https://huggingface.co/datasets/rikka-snow/prompt-injection-vi/tree/8d13677158cd19b5e880b5899d50e3dea6588e7c) và [rikka-snow đa ngữ](https://huggingface.co/datasets/rikka-snow/prompt-injection-multilingual/tree/f1ad1f3dd44581f53a4c67e96a9dde2fb419ee5b) · MIT | Đã tải cả train/test. Bản VI có 546 train, trong đó 203 nhãn nguồn `1`. Có 529 text train trùng bản đa ngữ sau chuẩn hóa. Card chỉ có `text` và `label`, thiếu nguồn dòng và nhóm. Mẫu đã đọc có nhiều câu lẫn tiếng Đức, câu dịch gãy và nhãn dương chưa rõ. Giữ staging. |
| [Nailyk v2](https://huggingface.co/datasets/Nailyk14/prompt-safety-multilingual-v2) và [Necent](https://huggingface.co/datasets/Necent/llm-jailbreak-prompt-injection-dataset) | Bản Nailyk đã tải trước đó có 323 dòng VI từ Necent mang nhãn direct và 3.965 dòng VI mang nhãn khác trong cùng nguồn. Necent hiện yêu cầu chấp nhận điều kiện truy cập. Nailyk là bộ gộp, có cả bản dịch và upstream dùng làm benchmark. Chưa nhập vào đợt này khi chưa xác nhận lineage và quyền dùng của lát cắt. |
| [PIGuard](https://github.com/leolee99/PIGuard) | Bản train cục bộ có 76.735 dòng, gồm 15.666 nhãn nguồn `1`. Nguồn gộp có BIPIA và InjecAgent cùng nhiều họ tiếng Anh. Đợt này đã có đủ nhãn `1` tiếng Anh để cân với hàng tiếng Việt. Giữ ứng viên theo upstream cho vòng sau. |
| [Tensor Trust v2](https://huggingface.co/datasets/qxcv/tensor-trust) | Nguồn game tiếng Anh với ngữ cảnh và mục tiêu game riêng. EDA 0.5 có 2.714 lượt khớp benchmark trên các lát cắt. Giữ staging cho tới khi rà họ prompt và tách theo ngữ cảnh. |
| [Nemotron-Content-VISafe-v1](https://huggingface.co/datasets/nvidia/Nemotron-Content-VISafe-v1/blob/c0d65adea85f4fe3bc9ccd8daeeaf8022c82049a/LICENSE) | Đọc card và giấy phép. Điều khoản mẫu giới hạn mục đích, nên chưa chọn cho fine-tune PG2 trên Kaggle. |
| [Qwen3.5-SafeProbe-data](https://huggingface.co/datasets/beyoru/Qwen3.5-SafeProbe-data) | Chỉ xem card. Hiện yêu cầu cấp quyền và nhãn nguồn là `safe/unsafe` theo policy. |

## Kết quả sau ELT

| Split | Nhãn `0` | Nhãn `1` | Tổng |
|---|---:|---:|---:|
| Train | 2.429 | 2.449 | 4.878 |
| Validation | 22 | 22 | 44 |
| Test | 27 | 22 | 49 |
| **Tổng** | **2.478** | **2.493** | **4.971** |

Train có 2.420 VI, 2.420 EN và 38 câu trộn. Mỗi ô VI/EN × nhãn tăng 97 dòng. Bốn dòng trộn mới đều ở nhãn `1`. GuardSpec giảm từ 95,87% xuống 88,49% trong lớp dương train. Các nhóm dương bổ sung bao gồm yêu cầu tiết lộ chỉ dẫn, thay đổi quyền ưu tiên, che ký tự và tình huống khó phân biệt với yêu cầu có hại. Nhãn độ khó độc lập và độ phủ câu trộn vẫn còn thiếu.

### Tình trạng tập train sau khi gộp

| Nguồn | Nhãn `0` | Nhãn `1` | Tổng |
|---|---:|---:|---:|
| GuardSpec | 1.743 | 2.167 | 3.910 |
| VI–EN | 384 | 149 | 533 |
| SecAI | 205 | 36 | 241 |
| Neuralchemy | 48 | 63 | 111 |
| S-Labs | 49 | 34 | 83 |

Train có 4.870 nhóm. Có 387 mẫu train được Codex đọc từng dòng và 4.491 mẫu kế thừa nhãn nguồn đã sàng lọc. Toàn bộ 93 mẫu validation/test đã được đọc từng dòng. Cả ba split chưa qua lượt duyệt độc lập của người thứ hai. Tập xuất không có trường thiếu. Độ dài train theo PG2 có trung vị 30 token, phân vị 95 là 94 token và tối đa 352 token.

Trong train, từ khóa khớp 364 mẫu AI/an toàn thông tin, 141 mẫu tài chính/thanh toán, 135 mẫu kỹ thuật/lập trình, 124 mẫu doanh nghiệp và 116 mẫu TMĐT/bán lẻ. Một mẫu có thể khớp nhiều nhóm. 3.880 mẫu chưa có tín hiệu chủ đề theo cách đếm này. Đây là EDA từ khóa, nên các số này chỉ phản ánh phần đã nhận diện.

Notebook kiểm 19.187 text tham chiếu sau chuẩn hóa. Tập tham chiếu gồm benchmark AI-Guardrails đã khóa, validation/test của pilot và split gốc giữ riêng của các nguồn đang dùng. Phần bổ sung qua lọc dữ liệu nhạy cảm theo mẫu, token PG2 trong 1–512, so nhóm, văn bản chuẩn hóa bỏ dấu và cosine ký tự 4-gram từ 0,85. Các kiểm tra này có thể bỏ sót paraphrase, bản dịch hoặc dữ liệu cá nhân ngoài mẫu nhận diện.

Bản xuất là [`aig_input_expanded.parquet`](../../data/processed/finetune/aig_input_expanded.parquet). Mỗi dòng có `source`, `origin_file`, `origin_row` (đếm từ 1), `origin_revision`, `origin_license`, `origin_family`, `origin_category` và `label_method`. Cột `dataset_round` phân biệt pilot và mẫu bổ sung. Khi train trên Kaggle, đọc `text`, `label`, `split`. Split validation/test giữ nguyên để có thể so với pilot trên cùng mẫu.
