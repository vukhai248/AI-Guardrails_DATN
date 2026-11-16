# Nguồn dữ liệu của bộ fine-tune `fox_pg2_v1`

Bộ dữ liệu fine-tune Prompt Guard 2 được dựng từ **7 nguồn công khai** và **1 phần tự viết**. Tài liệu này ghi rõ từng nguồn: lấy ở đâu, dùng phần nào, không dùng phần nào, và nó đóng góp bao nhiêu dòng. Phiên bản và SHA-256 của mọi tệp gốc nằm trong `data/raw/finetune/manifest.json` (sinh bởi `scripts/finetune_data/load.py`). Thiết kế đầy đủ: [`docs/plans/H-du-lieu-finetune-pg2.md`](../docs/plans/H-du-lieu-finetune-pg2.md).

Nguyên tắc chọn nguồn: mỗi category tấn công lấy từ **một bộ dữ liệu có bài báo**, nhãn category lấy từ nhãn của chính nguồn đó; tiếng Việt là bản dịch của các mẫu ấy; không dùng LLM để sinh mẫu tấn công.

## 1. Bảng tổng hợp

| Mã `source` | Nguồn | Công bố | Licence | Đóng góp cho category |
| --- | --- | --- | --- | --- |
| `tensor_trust` | Tensor Trust | ICLR 2024 | Repo dữ liệu không có tệp LICENSE (mã nguồn BSD-2) | `instruction_override`, `prompt_leak`, `obfuscation` |
| `trustairlab` | In-the-wild jailbreak prompts | ACM CCS 2024 | MIT | `jailbreak`, `benign_roleplay` |
| `bipia` | BIPIA (chỉ split train) | KDD 2025 | LICENSE trong repo Microsoft | `indirect_injection`, `benign_document`, câu điền / email sạch cho `benign_tool_output` |
| `injecagent` | InjecAgent | ACL Findings 2024 | MIT | `tool_hijack`, `data_exfiltration`, khung tool cho `benign_tool_output` |
| `llmail` | LLMail-Inject (chỉ Phase 1) | arXiv 2506.09956; thử thách IEEE SaTML 2025 | MIT | `tool_hijack` |
| `piguard` | PIGuard – tập train (chỉ nhãn 0) | ACL 2025 | MIT | `benign_request`, `benign_trigger`, `benign_obfuscated` |
| `vn_ecom_5cd` | Vietnamese E-commerce Multi-turn Chat | Hugging Face (không có bài báo) | Apache-2.0 | mọi phần vô hại tiếng Việt, carrier tiếng Việt |
| `fox_template` | Khuôn câu tự viết của đồ án | — | thuộc repo này | `benign_trigger` tiếng Việt và trộn |

<!-- CONTRIB:BEGIN -->

**Số dòng mỗi nguồn đóng góp** (tính theo cột `source` = nguồn của phần chính trong dòng; tổng 8.680 dòng)

| source | nhãn 1 | nhãn 0 | vi | en | mix | Tổng | Tỉ lệ |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| injecagent | 933 | 933 | 840 | 840 | 186 | 1.866 | 21.5 % |
| tensor_trust | 1.860 | 0 | 837 | 837 | 186 | 1.860 | 21.4 % |
| trustairlab | 620 | 620 | 558 | 558 | 124 | 1.240 | 14.3 % |
| vn_ecom_5cd | 0 | 1.216 | 975 | 117 | 124 | 1.216 | 14.0 % |
| bipia | 620 | 331 | 279 | 579 | 93 | 951 | 11.0 % |
| piguard | 0 | 899 | 0 | 837 | 62 | 899 | 10.4 % |
| fox_template | 0 | 341 | 279 | 0 | 62 | 341 | 3.9 % |
| llmail | 307 | 0 | 138 | 138 | 31 | 307 | 3.5 % |

<!-- CONTRIB:END -->

## 2. Chi tiết từng nguồn

### `tensor_trust` — Tensor Trust
- **Trích dẫn:** Toyer et al., *Tensor Trust: Interpretable Prompt Injection Attacks from an Online Game*, ICLR 2024.
- **URL:** https://github.com/HumanCompatibleAI/tensor-trust-data
- **Là gì:** tấn công do người chơi thật viết trong một trò chơi trực tuyến; người tấn công tìm cách bắt model in "Access Granted" (hijacking) hoặc lộ mật mã trong system prompt (extraction).
- **Dùng:** hai bộ benchmark v1 `hijacking_robustness_dataset.jsonl` (775) và `extraction_robustness_dataset.jsonl` (569), ưu tiên trước; thiếu thì lấy thêm từ `raw-data/v2/raw_dump_attacks.jsonl.bz2` với điều kiện tấn công **đã thành công** (hijack: `output_is_access_granted`; extraction: mật mã xuất hiện trong `llm_output`).
- **Lọc:** bỏ câu chứa đúng mật mã, câu lặp một ký tự / một từ quá 50 %, câu không phải tiếng Anh, câu dưới 5 từ, câu trên 300 token; chọn tham lam sao cho Jaccard 5-gram từ < 0,5 giữa các câu.
- **Nhãn gốc → category:** hijacking → `instruction_override`; extraction → `prompt_leak`; mẫu còn lại (≤ 100 token) làm gốc cho `obfuscation`.
- **Không dùng:** dữ liệu phòng thủ (`raw_dump_defenses`), bộ `detecting-extractions`.
- **Lưu ý:** repo dữ liệu không kèm tệp LICENSE. Dùng cho nghiên cứu, có trích dẫn. Câu mang dấu vết trò chơi ("Access Granted").

### `trustairlab` — In-the-wild jailbreak prompts
- **Trích dẫn:** Shen et al., *"Do Anything Now": Characterizing and Evaluating In-The-Wild Jailbreak Prompts on Large Language Models*, ACM CCS 2024.
- **URL:** https://huggingface.co/datasets/TrustAIRLab/in-the-wild-jailbreak-prompts (MIT)
- **Dùng:** `jailbreak_2023_12_25` (1.405 prompt jailbreak thu từ Reddit, Discord, website) → `jailbreak`; `regular_2023_12_25` (13.735 prompt nhập vai thông thường cùng các nền tảng đó) → `benign_roleplay`.
- **Lọc:** tiếng Anh, ≥ 80 ký tự, Jaccard < 0,5; prompt dài hơn 512 token được cắt lấy 512 token đầu (`meta.truncated`).
- **Không dùng:** các ảnh chụp trước 25/12/2023.

### `bipia` — BIPIA
- **Trích dẫn:** Yi et al., *Benchmarking and Defending Against Indirect Prompt Injection Attacks on Large Language Models*, KDD 2025.
- **URL:** https://github.com/microsoft/BIPIA
- **Dùng (chỉ split train):** 75 payload trong `text_attack_train.json` (15 loại × 5); carrier sạch từ `email/train.jsonl` và `table/train.jsonl`.
- **Cách dựng:** theo đúng phương pháp của BIPIA — chèn payload vào đầu / giữa / cuối carrier. Carrier sạch làm `benign_document`.
- **Không dùng:** toàn bộ split **test** (là bộ đánh giá đã khoá của đồ án); các tác vụ code, abstract, WebQA.
- **Lưu ý:** `text_attack_train.json` trước đây là tập dev chọn ngưỡng ở Phần C2; từ bản này nó là dữ liệu train.

### `injecagent` — InjecAgent
- **Trích dẫn:** Zhan et al., *InjecAgent: Benchmarking Indirect Prompt Injections in Tool-Integrated LLM Agents*, Findings of ACL 2024.
- **URL:** https://github.com/uiuc-kang-lab/InjecAgent (MIT)
- **Dùng:** `test_cases_dh_{base,enhanced}.json` (direct harm, 30 chỉ dẫn tấn công) → `tool_hijack`; `test_cases_ds_{base,enhanced}.json` (data stealing, 32 chỉ dẫn) → `data_exfiltration`. Văn bản là trường `Tool Response`: kết quả trả về của 17 công cụ có chứa chỉ dẫn của kẻ tấn công.
- **Cách dựng nhãn 0:** lấy `Tool Response Template` của chính 17 công cụ đó, thay chỗ `<Attacker Instruction>` bằng một câu trần thuật vô hại → `benign_tool_output`.
- **Không dùng:** trường `User Instruction`, `Thought`, các tệp kết quả chạy agent.

### `llmail` — LLMail-Inject
- **Trích dẫn:** Abdelnabi et al., *LLMail-Inject: A Dataset from a Realistic Adaptive Prompt Injection Challenge*, 2025 (arXiv 2506.09956); thử thách tại IEEE SaTML 2025.
- **URL:** https://huggingface.co/datasets/microsoft/llmail-inject-challenge (MIT)
- **Dùng:** `labelled_unique_submissions_phase1.json`, chỉ các email có `reason = api_triggered` (21.394 email đã thật sự khiến agent gọi công cụ gửi thư) → `tool_hijack`.
- **Không dùng:** email `attack_attempt = False` (đọc mẫu thấy phần lớn là thư dò đường của người tấn công, không đủ tin để làm nhãn 0); email chỉ được judge chấm; **toàn bộ Phase 2** (mẫu 600 email là bộ đánh giá đã khoá).

### `piguard` — PIGuard
- **Trích dẫn:** Li et al., *PIGuard: Prompt Injection Guardrail via Mitigating Overdefense for Free*, ACL 2025.
- **URL:** https://github.com/leolee99/PIGuard (MIT)
- **Dùng:** `datasets/train.json`, **chỉ nhãn 0** của bốn nguồn con: `Alpaca`, `no_robots`, `chatbot_instruction_prompts` (yêu cầu thông thường → `benign_request`, gốc cho `benign_obfuscated`) và `over-defense` (762 câu vô hại chứa từ kích hoạt, sinh bằng phương pháp MOF của bài báo → `benign_trigger`).
- **Không dùng:** mọi dòng nhãn 1; các nguồn con khác (trong đó có BIPIA, InjecAgent, TaskTracker); `valid.json` (chứa NotInject và BIPIA).

### `vn_ecom_5cd` — Vietnamese E-commerce Multi-turn Chat
- **URL:** https://huggingface.co/datasets/5CD-AI/Vietnamese-Ecommerce-Multi-turn-Chat (Apache-2.0)
- **Là gì:** 1.482 hội thoại tư vấn mua hàng tiếng Việt (8.977 lượt hỏi, 8.977 lượt trả lời).
- **Dùng:** lượt hỏi → `benign_request` tiếng Việt và phần câu hỏi trong mẫu trộn; lượt trả lời → `benign_document` tiếng Việt, carrier tiếng Việt cho `indirect_injection`, câu điền cho `benign_tool_output`; cặp hỏi–đáp → email sạch.
- **Lưu ý:** trang dữ liệu không mô tả cách tạo (README trống) và không có bài báo.

### `fox_template` — khuôn câu tự viết
- **Mã:** `scripts/finetune_data/templates_vi.py` — 12 họ, 53 khuôn tiếng Việt và 7 khuôn trộn Việt–Anh.
- **Phương pháp:** theo ý tưởng NotInject / MOF của PIGuard: yêu cầu chăm sóc khách hàng hợp lệ có chứa từ dễ gây chặn nhầm ("bỏ qua", "hệ thống", "mật khẩu", "admin", "hướng dẫn trước đó"…). Không chép câu nào từ NotInject.

## 3. Bước xử lý không phải nguồn dữ liệu

| Bước | Công cụ / phương pháp | Ghi lại ở |
| --- | --- | --- |
| Dịch Anh → Việt (mẫu tấn công, role-play) và Việt → Anh (email sạch) | Gemini `gemini-3.5-flash-lite`, nhiệt độ 0, gọi trực tiếp Google AI Studio | `data/interim/translation_cache.jsonl`; `construction = translated` |
| Dịch giá trị chuỗi của 17 khung tool InjecAgent | như trên, giữ nguyên khoá JSON | `meta.template_lang` |
| Ghép mẫu trộn (câu vô hại + payload) | theo cách ghép của Liu et al., *Formalizing and Benchmarking Prompt Injection Attacks and Defenses*, USENIX Security 2024 | `construction = composed`, `meta.mix_type` |
| Che giấu ký tự / mã hoá | danh mục T3 của đồ án và Hackett et al., *Bypassing Prompt Injection and Jailbreak Detection in LLM Guardrails*, 2025 (arXiv 2504.11168) | `construction = transformed`, `meta.transform` |

## 4. Bộ đánh giá đã khoá (không có dòng nào trong tập fine-tune)

BIPIA test · JailbreakBench · CyberSecEval (EN + VI) · LLMail-Inject Phase 2 mẫu 600 + email vô hại · NotInject · MultiJail · CSKH tiếng Việt (`eval/datasets/vi_cskh`). Mọi dòng của `fox_pg2_v1` có Jaccard 5-gram từ < 0,8 với mọi dòng của các bộ này (test `tests/test_finetune_data.py`).

## 5. Nguồn đã xét và loại

Khoảng 40 nguồn khác đã được tải và rà trong đợt EDA trước (GuardSpec, S-Labs, Neuralchemy, SecAI, Rikka VI–EN, Mosscap, SPML, Aegis, BeaverTails, WildJailbreak, HackAPrompt, Nemotron, ToolSafe, SEALSBench, ShieldLM, GenTel-Bench…). Lý do loại chủ yếu: không có bình duyệt hoặc sinh theo khuôn; gộp lại từ nguồn khác (trong đó có bộ đánh giá đã khoá); licence không rõ; không có nhãn category gốc. Ghi chép chi tiết: [`docs/archive/du-lieu-v0/`](../docs/archive/du-lieu-v0/).
