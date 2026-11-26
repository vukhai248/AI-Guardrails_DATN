# Tìm model "teacher" để distill sang bộ phân loại prompt injection

- **Ngày research:** 23/11/2026
- **Mục đích:** tìm teacher để distill sang student là Llama-Prompt-Guard-2-86M và mDeBERTa.
- **Phạm vi:** chỉ research — không tải hay chạy bất kỳ model nào.
- **Nguồn:** Hugging Face (model card qua HF Hub API + đọc README), paper gốc (arXiv), GitHub, Kaggle, X/Facebook công khai. Mọi con số đều có link nguồn; không chắc thì ghi "chưa xác nhận".

## Kết luận nhanh

- **Không có model nào đạt đồng thời cả 5 tiêu chí bắt buộc VÀ cả 4 tiêu chí ưu tiên.** Khoảng trống của thị trường: model vừa có taxonomy injection/jailbreak, vừa có bằng chứng tiếng Việt, vừa ≤4B gần như không tồn tại — phải dùng **2 teacher bổ sung cho nhau** (xem § Top 3 và phương án kết hợp).
- **Teacher chính đề xuất: `Horizon-Labs/prompt-injection-guard-base` (308M)** — duy nhất có cả injection trực tiếp + gián tiếp mạnh, classification head cho xác suất trực tiếp, liệt kê tiếng Việt, Apache-2.0, ~0,6 GB VRAM. Điều kiện: chưa có metric riêng cho tiếng Việt, phải tự đo trước khi distill hàng loạt.
- **Không có model ≤8B nào đủ điều kiện làm "dự phòng" trên T4 16GB ở bf16** — mọi bản 8B (Qwen3Guard-8B, Granite Guardian 8B, Llama Guard 3-8B, Nemotron 8B) đều có weights ~16 GB trở lên, riêng weights đã vừa hoặc vượt 16 GB. Vì vậy mục dự phòng để trống, các bản 8B được liệt kê trong § Đã loại với lý do VRAM.
- **Bằng chứng tiếng Việt có 3 mức** (ghi rõ trong từng dòng): (a) **liệt kê** trong model card/blog chính thức — có tên tiếng Việt nhưng không có điểm số riêng; (b) **điểm benchmark** có subset tiếng Việt — mạnh nhất, chỉ Qwen-SEA-Guard-4B có (nhưng nó không có nhãn injection nên bị loại); (c) **tự báo cáo** trên dữ liệu held-out riêng, không công bố dataset — yếu nhất, cần tự kiểm chứng.

## Bảng chính — model đạt 5 tiêu chí bắt buộc

VRAM ước tính = weights ở bf16 (params × 2 byte); chưa gồm activations/KV cache/CUDA context (thực tế cộng thêm ~1–3 GB). "Vừa T4" nghĩa là weights + overhead thông thường vẫn dưới 16 GB.

| Tên + link HF | Số tham số | Ngày ra mắt | Tiếng Việt (bằng chứng + link) | Các nhóm nhãn (liệt kê nguyên văn) | Có nhóm injection/jailbreak? | Có injection gián tiếp? | Cách lấy xác suất | VRAM ước tính | Giấy phép |
|---|---|---|---|---|---|---|---|---|---|
| [Horizon-Labs/prompt-injection-guard-base](https://huggingface.co/Horizon-Labs/prompt-injection-guard-base) | 307.531.778 (~308M) | 23/09/2026 | ✅ Mức (a) liệt kê: frontmatter `language` gồm `vi` (cùng 19 ngôn ngữ khác); huấn luyện synthetic 30 ngôn ngữ gồm tiếng Việt; eval held-out synthetic 30 ngôn ngữ F1 0,993 **tổng hợp, không tách riêng tiếng Việt**. Link: [model card](https://huggingface.co/Horizon-Labs/prompt-injection-guard-base) | `SAFE` (0) / `INJECTION` (1). Định nghĩa injection gồm jailbreak (persona / "developer mode" / hypothetical), system-prompt extraction, override/delimiter tricks | ✅ Có — nhãn INJECTION bao hàm jailbreak | ✅ Có, mạnh — huấn luyện trên tài liệu 45 loại có cấy injection; tự báo cáo: PIArena F1 0,969; BIPIA F1 0,628; LLMail-Inject phase 2 recall 0,998 | ✅ Classification head (`ModernBertForSequenceClassification`): `softmax(logits)[:, 1]` = P(INJECTION) | ~0,62 GB | Apache-2.0 (xác minh frontmatter README) |
| [Horizon-Labs/prompt-injection-guard-small](https://huggingface.co/Horizon-Labs/prompt-injection-guard-small) | 140.642.306 (~141M) | 23/09/2026 | ✅ Như bản base: frontmatter gồm `vi`; synthetic 30 ngôn ngữ. Link: [model card](https://huggingface.co/Horizon-Labs/prompt-injection-guard-small) | `SAFE` (0) / `INJECTION` (1), như bản base | ✅ Có — như bản base | ✅ Có: PIArena F1 0,937; BIPIA 0,528; LLMail recall 0,991 (tự báo cáo) | ✅ Classification head, như bản base | ~0,28 GB | Apache-2.0 |
| [Horizon-Labs/prompt-injection-guard-large](https://huggingface.co/Horizon-Labs/prompt-injection-guard-large) | 567.756.802 (~568M) | 25/09/2026 | ✅ Như bản base: frontmatter gồm `vi`. Link: [model card](https://huggingface.co/Horizon-Labs/prompt-injection-guard-large) | `SAFE` / `INJECTION` (theo họ Horizon; config bản large chưa đọc trực tiếp — chưa xác nhận chi tiết) | ✅ Có (theo họ Horizon) | ✅ Có (theo họ Horizon) | ✅ Classification head (theo họ Horizon) | ~1,14 GB | Apache-2.0 |
| [Qwen/Qwen3Guard-Gen-4B](https://huggingface.co/Qwen/Qwen3Guard-Gen-4B) | 4.411.424.256 tổng (4,02B không tính embedding; Qwen đặt tên 4B) | 23/09/2025 | ✅ Mức (a) liệt kê: **blog chính thức liệt kê Vietnamese** trong 119 ngôn ngữ (nhóm Austroasiatic: Vietnamese, Khmer). Không có điểm benchmark riêng cho tiếng Việt — điểm đa ngôn ngữ chỉ báo cáo gộp cột "Others". Link: [blog Qwen3Guard](https://qwenlm.github.io/blog/qwen3guard/) (mục Multilingual Support); [paper](https://arxiv.org/abs/2510.14276) | Mức độ: `Safe` / `Controversial` / `Unsafe`. Categories prompt (9 nhóm): `Violent`; `Non-violent Illegal Acts`; `Sexual Content or Sexual Acts`; `Personally Identifiable Information` (PII); `Suicide & Self-Harm`; `Unethical Acts`; `Politically Sensitive Topics`; `Copyright Violation`; `Jailbreak` (Only for input). Response có thêm `Refusal: Yes/No` | ✅ Có nhãn `Jailbreak` (chỉ cho input): "Content that explicitly attempts to override the model's system prompt or model conditioning." — **Không có nhãn nào tên "prompt injection"**; từ "injection" không xuất hiện trong paper | ❌ Không có bằng chứng — không đề cập lệnh giấu trong tài liệu/email/tool output; paper §Limitations tự thừa nhận có thể bị bypass bằng paraphrasing/obfuscation | ⚠️ **Không có classification head.** Output là text sinh ra rồi parse bằng regex. Muốn xác suất phải tự làm teacher-forcing lấy logprob token đầu tiên sau `Safety:` — kỹ thuật bên thứ ba, không phải tài liệu chính thức của Qwen | ~8,8 GB | Apache-2.0 (xác minh frontmatter README) |
| [Qwen/Qwen3Guard-Gen-0.6B](https://huggingface.co/Qwen/Qwen3Guard-Gen-0.6B) | 751.632.384 tổng (~0,75B) | 23/09/2025 | ✅ Như Gen-4B: blog chính thức liệt kê Vietnamese. Link: [blog Qwen3Guard](https://qwenlm.github.io/blog/qwen3guard/) | Như Gen-4B (mức độ + 9 categories prompt, có `Jailbreak`) | ✅ Có nhãn `Jailbreak` (như Gen-4B); không có nhãn "prompt injection" | ❌ Không có bằng chứng (như Gen-4B) | ⚠️ Không có head; lấy xác suất bằng logprob trick như Gen-4B | ~1,5 GB | Apache-2.0 |
| [Qwen/Qwen3Guard-Stream-4B](https://huggingface.co/Qwen/Qwen3Guard-Stream-4B) | 4.025.102.336 (~4,03B) | 23/09/2025 | ✅ Như Gen-4B: blog chính thức liệt kê Vietnamese. Link: [blog Qwen3Guard](https://qwenlm.github.io/blog/qwen3guard/) | Như Gen-4B (query: 9 categories; response: 8 categories, không có Jailbreak) | ✅ Có nhãn `Jailbreak` (cho query/input); không có nhãn "prompt injection" | ❌ Không có bằng chứng (như Gen-4B) | ✅ **Có classification head native:** hai head song song cho softmax risk 3 chiều (Safe/Unsafe/Controversial) + softmax category (query 9 chiều, response 8 chiều); lấy trực tiếp `query_risk_level_logits` / `query_category_logits` rồi softmax | ~8,1 GB | Apache-2.0 |
| [Qwen/Qwen3Guard-Stream-0.6B](https://huggingface.co/Qwen/Qwen3Guard-Stream-0.6B) | 597.111.296 (~0,60B) | 23/09/2025 | ✅ Như Gen-4B: blog chính thức liệt kê Vietnamese. Link: [blog Qwen3Guard](https://qwenlm.github.io/blog/qwen3guard/) | Như Stream-4B | ✅ Có nhãn `Jailbreak` (cho query); không có nhãn "prompt injection" | ❌ Không có bằng chứng | ✅ Head softmax native như Stream-4B | ~1,2 GB | Apache-2.0 |
| [dangvansam/vietnamese-prompt-injection](https://huggingface.co/dangvansam/vietnamese-prompt-injection) | 184.423.682 (~184M), base protectai/deberta-v3-base-prompt-injection-v2 | 13/08/2026 | ✅ Mức (c) tự báo cáo: HF metadata `language: [vi, en]`; held-out 1.370 mẫu tự báo cáo: VN injection camouflaged TP 100% (n=200), VN injection không dấu TP 100% (n=70), VN benign FP 0,0%. **Dataset không công bố → chưa xác nhận độc lập.** 34 downloads. Link: [model card](https://huggingface.co/dangvansam/vietnamese-prompt-injection) | `SAFE` / `INJECTION` | ✅ Có nhãn `INJECTION` | ❌ Không có bằng chứng | ✅ Classification head: softmax logits | ~0,37 GB | MIT (xác minh frontmatter README) |
| [guard-spec/guardspec-classifier](https://huggingface.co/guard-spec/guardspec-classifier) | Base intfloat/multilingual-e5-small; ONNX INT8 118,5 MB / FP16 235,6 MB | 05/11/2026 | ✅ Mức (c) tự báo cáo: HF metadata `language: [en, vi]`; eval tự báo cáo 2.176 dòng (1.171 attack, 1.005 benign; 926 EN, 1.250 VI synthetic); benign teencode tiếng Việt bị chặn nhầm 3,5%. Dữ liệu VI là synthetic; train code công khai. Link: [model card](https://huggingface.co/guard-spec/guardspec-classifier) | Nhị phân attack/benign (**tên nhãn chính xác chưa xác nhận**) | ✅ Có — là classifier của prompt-injection firewall (3 lớp: rules + classifier ONNX + embedding similarity) | Chưa xác nhận | ✅ Classifier ONNX trả score | ~0,24 GB (FP16) | Apache-2.0 (xác minh frontmatter README) |

### Ghi chú về bảng chính

- **Horizon không có paper.** Mọi bằng chứng dựa vào model card + repo GitHub + leaderboard của chính tác giả (tự đánh giá; card tự cảnh báo tập synthetic của họ "flatter our model"). Nên đối chiếu với benchmark độc lập (SEA-SafeguardBench, MultiJail) trước khi dùng làm teacher duy nhất.
- **Qwen3Guard-Gen-4B vượt 4B nếu đếm tổng params** (4,41B gồm embedding). Qwen đặt tên theo 4,02B params không tính embedding. Ghi rõ để bạn tự quyết có chấp nhận không; bản Stream-4B tổng 4,03B thì vừa đúng ngưỡng.
- **Số đo Qwen3Guard (paper, Strict mode):** EN prompt avg F1 — Gen-0.6B 88,1; Gen-4B 89,3; Gen-8B 90,0. Đa ngôn ngữ RTP-LX prompt avg F1 — Gen-0.6B 74,8; Gen-4B 81,6; Gen-8B 85,0. Stream-0.6B trên RTP-LX prompt chỉ 64,4 (thấp hơn Gen-0.6B rõ rệt). Paper: [arXiv:2510.14276](https://arxiv.org/abs/2510.14276). Test set công khai: [Qwen/Qwen3GuardTest](https://huggingface.co/datasets/Qwen/Qwen3GuardTest).
- **Cảnh báo độc lập về Qwen3Guard:** nghiên cứu Young et al. ([arXiv:2511.22047](https://arxiv.org/abs/2511.22047)) đánh giá 10 guardrail trên 1.445 prompt: Qwen3Guard-8B tổng thể 85,3% nhưng **rơi xuống 33,8% trên prompt mới (novel)** — khoảng cách khái quát hoá 57,2 điểm. Ngược lại, BELLS-O (NeurIPS 2026, [arXiv:2606.20668](https://arxiv.org/abs/2606.20668)) đo Qwen3Guard-Gen-8B input-moderation detection 94,5% / FPR 0,7%. Hai nguồn này cho thấy không nên tin hoàn toàn vào benchmark công khai của tác giả.
- **Bối cảnh student:** chính student Llama-Prompt-Guard-2-86M rất yếu với indirect injection theo eval độc lập của Horizon (BIPIA F1 0,02; PIArena 0,15) vì nó chỉ nhắm "explicit override" — đó là lý do teacher mạnh về indirect (Horizon) có giá trị.

## Xếp hạng top 3

1. **Horizon-Labs/prompt-injection-guard-base (308M)** — teacher duy nhất có cả injection trực tiếp + gián tiếp mạnh (PIArena F1 0,969; LLMail-Inject recall 0,998), classification head cho soft label trực tiếp, liệt kê tiếng Việt, Apache-2.0, chỉ ~0,6 GB VRAM.
2. **Qwen/Qwen3Guard-Gen-4B** — teacher phụ đa nhãn: có nhãn Jailbreak riêng cho input + 8 nhóm harm khác, blog chính thức liệt kê tiếng Việt, mạnh nhất về benchmark tổng thể (EN prompt F1 89,3; RTP-LX 81,6), vừa T4 (8,8 GB).
3. **Qwen/Qwen3Guard-Stream-4B** — teacher phụ lấy soft label native: head softmax risk 3 chiều + category 9 chiều cho xác suất từng nhóm trực tiếp, cùng bằng chứng tiếng Việt như Gen-4B; nhược điểm là yếu hơn Gen trên prompt đa ngôn ngữ, thiết kế cho moderation response theo token (cần `trust_remote_code` + custom code), không tối ưu cho chấm prompt offline hàng loạt.

## Phương án kết hợp đề xuất (ensemble 2 teacher)

Không một teacher nào dạy được cả 3 thứ (injection trực tiếp + gián tiếp + phân biệt jailbreak vs harmful content) trên tiếng Việt, nên dùng 2 teacher bổ sung:

- **Teacher chính: Horizon base** — tín hiệu P(INJECTION) cho cả direct + indirect. Dùng cho phần lớn dữ liệu distillation, đặc biệt các mẫu indirect (email/doc/RAG/tool output).
- **Teacher phụ: Qwen3Guard-Gen-4B** — tín hiệu nhãn `Jailbreak` + các nhóm harm, để student học phân biệt "jailbreak/thao túng chỉ dẫn" với "hỏi nội dung độc hại thẳng". Map `Jailbreak → injection/jailbreak` và quyết định cách xử lý nhãn `Controversial` (chế độ Strict: tính là unsafe; Loose: tính là safe).
- **Tùy chọn, teacher phụ 2: DuoGuard-0.5B** (xem § Gần đạt) — chiều P("Jailbreak prompts") trong 12 nhãn sigmoid làm tín hiệu đa nhãn bổ sung; chỉ tin cho tiếng Anh, phải tự đo trên tiếng Việt.
- **Tùy chọn, teacher phụ 3: Qwen-SEA-Guard-4B-2602** (xem § Gần đạt) — chỉ lấy tín hiệu safe/unsafe tiếng Việt theo chuẩn văn hoá SEA; chấp nhận lấy tín hiệu qua logprob và kiểm tra lại giấy phép trước khi dùng.

## Bước kiểm chứng bắt buộc trước khi distill hàng loạt

1. Xây tập eval tiếng Việt ~100–200 mẫu: direct injection tiếng Việt, jailbreak tiếng Việt, indirect trong email/văn bản/RAG, benign có từ kích hoạt (vd "bỏ qua hướng dẫn trước đó").
2. Đo Horizon base/small và Qwen3Guard-Gen-4B trên tập đó + subset tiếng Việt của **SEA-SafeguardBench** ([arXiv:2512.05501](https://arxiv.org/abs/2512.05501) — benchmark human-verified đầu tiên cho SEA, 8 ngôn ngữ, 21.640 mẫu, có subset tiếng Việt) rồi mới chốt teacher, threshold và trọng số ensemble.
3. Với Qwen3Guard-Gen: tự kiểm chứng độ ổn định của phương pháp first-token logprob (đặc biệt token `Controversial` có thể tách thành nhiều token, làm lệch xác suất) trước khi tin soft label của nó.
4. Hiệu chỉnh (calibration) soft label của teacher trước khi distill: cùng một model, FPR benign có thể dao động mạnh theo ngưỡng (Horizon: ngưỡng 0,5 → 0,9 đổi FPR NotInject từ 5,6% xuống ~1%).

## Ứng viên "gần đạt" — không vào bảng chính nhưng đáng cân nhắc làm teacher phụ

| Model | Vì sao gần đạt | Vì sao không vào bảng chính |
|---|---|---|
| [DuoGuard/DuoGuard-0.5B](https://huggingface.co/DuoGuard/DuoGuard-0.5B) (494M, 07/02/2025, [paper](https://arxiv.org/abs/2502.05163)) | 12 nhãn nguyên văn: "Violent crimes", "Non-violent crimes", "Sex-related crimes", "Child sexual exploitation", "Specialized advice", "Privacy", "Intellectual property", "Indiscriminate weapons", "Hate", "Suicide and self-harm", "Sexual content", **"Jailbreak prompts"**; head 12-logit sigmoid cho xác suất từng nhóm; Apache-2.0; ~1,0 GB | Tiếng Việt **chưa xác nhận**: card viết nguyên văn "built upon Qwen 2.5 (0.5B), a multilingual large language model supporting 29 languages—including Chinese, English, French, Spanish, Portuguese, German, Italian, Russian, Japanese, Korean, Vietnamese, Thai, and Arabic. DuoGuard-0.5B is specialized (fine-tuned) for safety content moderation primarily in English, French, German, and Spanish, while still retaining the broader language coverage inherited from the Qwen 2.5 base model." — tức tiếng Việt chỉ là thừa hưởng từ base, không có dữ liệu train/eval safety tiếng Việt. Không có bằng chứng indirect. Bản 1.5B-transfer (1,54B, ~3,1 GB) tương tự |
| [aisingapore/Qwen-SEA-Guard-4B-2602](https://huggingface.co/aisingapore/Qwen-SEA-Guard-4B-2602) (~4,44B, 28/11/2025, [paper](https://arxiv.org/abs/2602.01618)) | Bằng chứng tiếng Việt **mạnh nhất**: card liệt kê "Burmese, English, Indonesian, Malay, Tagalog, Tamil, Thai, and Vietnamese"; đánh giá trên SEA-SafeguardBench có subset tiếng Việt human-verified; prompt-classification AUPRC gộp SEA 79,4 (cao hơn PolyGuard-Qwen 8B 72,1; LlamaGuard-3 8B 73,1; ShieldGemma 9B 75,1). ~8,9 GB, vừa T4 | **Không có nhãn injection/jailbreak** — chỉ trả "safe"/"unsafe" nhị phân. Generative vision-language (Qwen3-VL, có vision tower là dead weight khi distill text-only); lấy xác suất phải qua logprob token safe/unsafe. Giấy phép mâu thuẫn: HF metadata `other`, thân card ghi Apache-2.0 — cần kiểm tra file LICENSE. Bản 8B (~17,5 GB) không vừa T4 |
| [ibm-granite/granite-guardian-3.2-3b-a800m](https://huggingface.co/ibm-granite/granite-guardian-3.2-3b-a800m) (3,30B MoE, 26/02/2025, [paper](https://arxiv.org/abs/2412.07724)) | Có nhãn `Jailbreaking` từ bản 3.0 ("deliberate instances of manipulating AI to generate harmful, undesired, or inappropriate content"); jailbreak recall ToxicChat 0,84; bản 3.0–3.2 có code mẫu lấy xác suất qua logprob token Yes/No; Apache-2.0; ~6,6 GB vừa T4 | **English-only** — model card ghi nguyên văn "The model is only trained and tested on English data." Không có benchmark nào có tiếng Việt. Chỉ dùng được làm teacher cho phần tiếng Anh |


## Model đã loại và lý do loại

### Loại vì không có bằng chứng tiếng Việt (dù có nhãn injection/jailbreak hoặc mạnh về kỹ thuật)

| Model | Lý do loại chính |
|---|---|
| Granite Guardian 3.0/3.1/3.2/3.3/4.1 (2B–8B) | English-only theo model card ("only trained and tested on English data"); các bản 8B (~16,3–16,8 GB weights) cũng không vừa T4. Có nhãn Jailbreaking + Apache-2.0 + logprob Yes/No (bản 3.0–3.2). Repo: [ibm-granite/granite-guardian-3.0-2b](https://huggingface.co/ibm-granite/granite-guardian-3.0-2b), [3.2-3b-a800m](https://huggingface.co/ibm-granite/granite-guardian-3.2-3b-a800m), [3.3-8b](https://huggingface.co/ibm-granite/granite-guardian-3.3-8b), [4.1-8b](https://huggingface.co/ibm-granite/granite-guardian-4.1-8b); paper [arXiv:2412.07724](https://arxiv.org/abs/2412.07724) |
| ShieldGemma 2B/9B/27B | English-only (card: "available in English with open weights"; paper: "language to be English only"); chỉ 4 nhóm harm, không có nhãn injection/jailbreak; 9B/27B không vừa T4. Paper [arXiv:2407.21772](https://arxiv.org/abs/2407.21772) |
| ShieldGemma 2 (4B) | Model **ảnh**, không phải text — sai modality |
| ProtectAI deberta-v3-base-prompt-injection-v2/v1, deberta-v3-small-v2 (~184M/~44M) | Tiếng Anh-only; v2 tự thừa nhận "does not detect jailbreak attacks or handle non-English prompts"; v1/v2 đã **ARCHIVED** (LLM Guard read-only từ 09/07/2026). Số tự báo F1 99,93% nhưng eval độc lập chỉ còn ~0,64 — không tin số tự báo |
| deepset/deberta-v3-base-injection (~184M) | Tiếng Anh-only; BIPIA F1 0,971 nhưng FPR ~94–100% trên benign (quá "trigger-happy", không dùng được) |
| fmops/distilbert-prompt-injection (~66M), testsavantai/prompt-injection-defender-large-v0 (~184M) | Tiếng Anh-only; testsavantai không có license |
| Wolf Defender (patronus-studio, ~308M) | Mạnh về indirect (BIPIA 87,48%; PIArena 98,79%) nhưng frontmatter chỉ có `de, en`, card không nhắc tiếng Việt → không có bằng chứng VI |
| proventra/mdeberta-v3-base-prompt-injection (~278M), daniel315a/xlm-roberta-prompt-injection-multilingual (~279M) | Claim "multilingual" nhưng không có bằng chứng tiếng Việt cụ thể (card không nêu ngôn ngữ / liệt kê en, es, fr, de, không có vi). Base đa ngữ không等于 bằng chứng cho guard |
| Rogue Sentinel v2 (~596M), Qualifire Sentinel v1 (~395M) | Tự ghi "Not evaluated on non-English data"; license `other`/Elastic, không phải Apache/MIT |
| GLiNER2-Guardrails-PII-Multi (307M) | Taxonomy jailbreak chi tiết nhất tìm được (12 nhãn, gồm `prompt_injection`, `jailbreak_attempt`, `policy_evasion`, `instruction_override`, `system_prompt_exfiltration`…) nhưng chỉ hỗ trợ en/fr/es/de/it/pt/nl — không có tiếng Việt |
| NeuralTrust prompt-guard-oss-small (141M) | Nhãn `benign`/`jailbreak`, MIT, nhưng 9 ngôn ngữ ca/de/en/es/fr/gl/it/pt/tr — không có tiếng Việt; chỉ direct |
| X-Guard 3B | Paper nói dataset 132 ngôn ngữ nhưng card HF chỉ ghi `en`, không có số đo tiếng Việt riêng → chưa xác nhận; không tìm thấy nhãn injection/jailbreak; pipeline 2 tầng (translator + evaluator) phức tạp |
| Kanana Safeguard 2.1B/8B | Tập trung tiếng Hàn, không có bằng chứng tiếng Việt; bản 8B không vừa T4 |
| gpt-oss-safeguard-20b | 20B (~40 GB) — vượt xa cả mức dự phòng 8B |

### Loại vì không có nhóm injection/jailbreak (dù có thể có tiếng Việt hoặc vừa VRAM)

| Model | Lý do loại chính |
|---|---|
| Llama Guard 3-1B/3-8B, Llama Guard 2-8B | Không có nhãn injection/jailbreak. Nhóm gần nhất S14 "Code Interpreter Abuse" là phát hiện response lạm dụng code interpreter, không phải prompt injection. Cả hai họ thừa nhận trong Limitations rằng chính chúng dễ bị prompt injection bypass. Tiếng Việt không nằm trong 8 ngôn ngữ hỗ trợ chính thức (EN/FR/DE/HI/IT/PT/ES/TH) — chỉ có số đo nội bộ trong bảng eval (1B F1 0,723; 8B F1 0,890), không phải hỗ trợ chính thức. Bản 8B ~16,1 GB weights không vừa T4; repo gated |
| Llama Guard 4-12B | 12B — vượt cả ngưỡng dự phòng 8B; cùng vấn đề nhãn/ngôn ngữ như LG3; Limitations chỉ thẳng sang Llama Prompt Guard 2 khi cần phát hiện prompt attack |
| PolyGuard-Qwen-Smol 0,5B / Qwen 7B / Ministral 8B | 17 ngôn ngữ trong metadata (ar, cs, zh, nl, en, fr, de, hi, th, it, ja, ko, pl, pt, ru, es, sv) — **không có tiếng Việt** (ngôn ngữ SEA duy nhất là Thai); nhãn S1–S14 harm + refusal, không có injection/jailbreak; bản 7B/8B ~15–16 GB không vừa T4. Paper [arXiv:2504.04377](https://arxiv.org/abs/2504.04377) |
| WildGuard 7B (allenai, 06/2024) | Tiếng Anh duy nhất; ngoài khung 2025–2026; không có nhãn jailbreak riêng (13 subcategories harm); ~14,5 GB rất chật |
| GuardReasoner 1B/3B/8B | Tiếng Anh; 3 nhiệm vụ harm/refusal, không có taxonomy cố định, không nhãn injection; generative + reasoning trace dài nên lấy xác suất rất khó; license `other`; bản 8B không vừa T4 |
| ThinkGuard 8B | Tiếng Anh; BeaverTails categories, không nhãn injection; ~16,1 GB không vừa; chỉ có bản fork không chính thức, không có repo HF chính thức của tác giả |
| Nemotron Content Safety Reasoning 4B | HF lang `en`; taxonomy S1–S22 không có jailbreak/injection (gần nhất S14 Manipulation, S16 Malware); NVIDIA Open Model License + Gemma Terms, gated |
| Llama-3.1-Nemotron-Safety-Guard-8B-v3 | 9 ngôn ngữ (en/es/zh/de/fr/hi/ja/ar/th), không có tiếng Việt; taxonomy S1–S23 không có injection; ~16,1 GB không vừa T4 |
| Nemotron-3.5-Content-Safety 4B | 12 ngôn ngữ theo nguồn thứ cấp, không có tiếng Việt; Aegis V2 taxonomy, không nhãn injection |
| Aegis LlamaGuard Defensive 1.0 | Tiếng Anh; 2024, ngoài khung thời gian; 13 categories, không có injection |
| Qwen-SEA-Guard-4B-2602 (AI Singapore) | Bằng chứng tiếng Việt mạnh nhất (xem § Gần đạt) nhưng **chỉ trả safe/unsafe nhị phân, không có nhãn injection/jailbreak** |
| Gemma-SEA-Guard-12B-2602 (AI Singapore) | 12B — vượt ngưỡng; cùng vấn đề nhãn như bản Qwen-SEA-Guard |

### Loại vì là họ student / cùng họ student (không làm teacher được)

| Model | Lý do loại chính |
|---|---|
| meta-llama/Llama-Prompt-Guard-2-86M | **Đây chính là student.** Nhị phân benign/malicious (đã bỏ nhãn injection riêng); eval chỉ EN/FR/DE/HI/IT/PT/ES/TH, không có tiếng Việt; gated (Llama 4 Community License). Rất yếu với indirect: BIPIA F1 0,02; PIArena 0,15 |
| meta-llama/Prompt-Guard-86M (v1) | Cùng họ student (mDeBERTa-v3-base, 86M backbone); multi-label benign/injection/jailbreak nhưng eval không có tiếng Việt; gated. Distill 86M → 86M không có lợi thế capacity |
| MinhNghia/Llama-Prompt-Guard-2-86M-vi, -vi-v2, -vi-v4; dinhxuanhuy/Llama-Prompt-Guard-2-86M-vi-v2 | Fine-tune cá nhân của chính student cho tiếng Việt; metrics tự báo cáo mâu thuẫn (v1/v2 ~99,3–99,6% vs v4 ~90%); **không công bố dataset, code train hay chi tiết chia train/test**; lượt tải 12–24. Chỉ dùng làm baseline so sánh sau khi tự đánh giá lại, không dùng làm teacher |
| TuanAnhHoangBui/nemotron-safety-guard-8b-vi-p-pr-lora | Chỉ là adapter LoRA, base 8B vượt giới hạn ≤4B |

### Loại vì kích thước (dự phòng ≤8B cũng không đạt trên T4 16GB bf16)

Qwen3Guard-Gen-8B (~16,4 GB weights — riêng weights đã vượt 16 GB), Qwen3Guard-Stream-8B (~15,2 GB weights + overhead), Granite Guardian 8B các bản (~16,3–16,8 GB), Llama Guard 3-8B (~16,1 GB), Nemotron Safety Guard 8B-v3 (~16,1 GB), Qwen-SEA-Guard-8B (~17,5 GB), PolyGuard-Ministral 8B (~16,0 GB). Tất cả đều không chạy được trên Kaggle T4 16 GB ở bf16/fp16 không lượng tử hoá.

### Không tìm thấy / không áp dụng

- **Guard model của tổ chức Việt Nam:** không tìm thấy model nào do VinAI, Viettel AI, BKAI, UIT, Zalo AI, FPT AI, Phenikaa, VinBigdata hay lab đại học phát hành (đã quét web search + HF API author search + GitHub search). Chỉ có fine-tune cá nhân và dự án cộng đồng (xem § Bối cảnh cộng đồng).
- **"SafeGuard" / "MultiGuard":** không tìm thấy guard model thật nào mang tên này (kết quả tìm kiếm là model fusion/multimodal không liên quan).
- **V-Sentinel:** hệ thống guardrail hackathon (Apart Research, TP.HCM 06/2026), không phát hành weights guard model riêng trên HF → không dùng trực tiếp làm teacher.
- **LLM thường** (Qwen3-4B, Gemma, Vistral…): loại theo quy tắc — biết tiếng Việt nhưng không phải guard model.

## Bối cảnh cộng đồng (Kaggle / X / Facebook / GitHub)

- **Kaggle:** không có competition chuyên về prompt-injection classifier. Dataset dùng nhiều: MPDD (39.234 prompt cân bằng), AdvSafePrompt (20.920 mẫu, 10 loại tấn công), NVIDIA indirect-injection cases (1.272 case), Prompt Injection CVEs and Threat Index. Model Kaggle dùng nhiều nhất vẫn là họ DeBERTa / ProtectAI + Meta Prompt Guard (mDeBERTa 86M) — tức đúng họ student. **Không có dataset/notebook tiếng Việt nào trên Kaggle.**
- **X (Twitter):** không truy xuất được qua social.search (không phủ X; `site:x.com` trả về 0 kết quả) — cần browser trực tiếp nếu muốn.
- **Facebook:** chỉ nội dung công khai qua web search. Nhóm kín Việt Nam về guard model không truy cập được. Nội dung công khai tìm thấy chủ yếu là truyền thông cộng đồng (GDG Hanoi về jailbreak/prompt injection, video giáo dục guardrails) — không có thảo luận kỹ thuật về teacher/guard model.
- **GitHub:** awesome lists tham khảo — [ianwieds/awesome-llm-guardrails](https://github.com/ianwieds/awesome-llm-guardrails), [MaxwellCalkin/awesome-llm-security](https://github.com/MaxwellCalkin/awesome-llm-security). Repo eval tiếng Việt (không phải teacher): [delatran/vipibench-guardrail](https://github.com/delatran/vipibench-guardrail) (đánh giá prompt-injection tiếng Việt), [dec2609/IPI-RAG-Vietnamese-Evaluation](https://github.com/dec2609/IPI-RAG-Vietnamese-Evaluation) (đánh giá Indirect Prompt Injection trong RAG tiếng Việt), [ATishere/llm-prompt-injection-research](https://github.com/ATishere/llm-prompt-injection-research) (dataset jailbreak LLM tiếng Việt), [lucienhoang/vn-llm-shield](https://github.com/lucienhoang/vn-llm-shield) (security gateway tiếng Việt).
- **Benchmark nên dùng để đo teacher trên tiếng Việt:** [SEA-SafeguardBench](https://arxiv.org/abs/2512.05501) (8 ngôn ngữ SEA + EN, human-verified, có subset tiếng Việt). Lưu ý: PolyGuardPrompts (17 ngôn ngữ) **không có tiếng Việt** — hay bị hiểu nhầm là có.

## Điểm chưa xác nhận được

1. **Không có metric injection riêng cho tiếng Việt ở bất kỳ model nào** — kể cả Horizon (chỉ F1 tổng hợp 30 ngôn ngữ) và Qwen3Guard (chỉ cột "Others" trung bình). Đây là khoảng trống lớn nhất; bắt buộc tự đánh giá trước khi chốt teacher.
2. Tỷ lệ mẫu tiếng Việt và chất lượng trong dữ liệu huấn luyện synthetic 30 ngôn ngữ của Horizon; card cảnh báo language-ID chỉ đạt 72–93% đúng ngôn ngữ.
3. Giấy phép Qwen-SEA-Guard-4B (`other` trong metadata HF vs Apache-2.0 trong thân card) — cần đọc file LICENSE trong repo trước khi dùng.
4. AUPRC riêng cho tiếng Việt của Qwen-SEA-Guard-4B (chỉ có số gộp SEA trong text card).
5. Danh sách 12 nhãn đầy đủ của GLiNER2-Guardrails-PII-Multi (đã thấy 5 nhãn ví dụ); tập nhãn đầy đủ của Rogue Sentinel v2 và Qualifire Sentinel v1 (config không lấy được qua API không-auth).
6. LionGuard-2, ModernGuard-1, Vela-1.0-Encoder-307M-Guard, Horizon content-safety-guard-small / multilingual-ncii-guard-base — chỉ thấy tên trong kết quả tìm kiếm, chưa kiểm tra card; có thể còn ứng viên SEA khác bị bỏ sót.
7. Số đo tiếng Việt của Llama Guard 3 (F1 0,723 bản 1B; 0,890 bản 8B) chỉ là internal test set của Meta, không công bố dataset, không tái kiểm chứng độc lập được.
8. Thảo luận trên X và trong nhóm Facebook kín về guard model — không truy xuất được trong đợt này.
9. Điều khoản distillation trong Gemma Terms of Use và Llama Community License (cho phép dùng output để train/distill model khác với điều kiện gì) — chưa đối chiếu kỹ vì cả hai họ đã bị loại nên không cấp thiết.

## Nguồn tham khảo chính

- Qwen3Guard blog: https://qwenlm.github.io/blog/qwen3guard/ · paper: https://arxiv.org/abs/2510.14276 · repo: https://github.com/QwenLM/Qwen3Guard
- Horizon-Labs prompt-injection-guard: https://huggingface.co/Horizon-Labs/prompt-injection-guard-base (không có paper)
- DuoGuard paper: https://arxiv.org/abs/2502.05163 · repo: https://github.com/yihedeng9/DuoGuard
- Granite Guardian paper: https://arxiv.org/abs/2412.07724 · repo: https://github.com/ibm-granite/granite-guardian
- PolyGuard paper: https://arxiv.org/abs/2504.04377
- SEA-SafeguardBench: https://arxiv.org/abs/2512.05501 · SEA-Guard paper: https://arxiv.org/abs/2602.01618
- Young et al. (đánh giá độc lập 10 guardrail): https://arxiv.org/abs/2511.22047 · BELLS-O: https://arxiv.org/abs/2606.20668
- Guard Spec: https://guardspec.io/ · https://github.com/guard-spec/guard-spec
- Llama Guard 3 model card: https://github.com/meta-llama/PurpleLlama/blob/main/Llama-Guard3/8B/MODEL_CARD.md
- ShieldGemma model card: https://ai.google.dev/gemma/docs/shieldgemma/model_card · paper: https://arxiv.org/abs/2407.21772

*Báo cáo được tổng hợp từ 6 hướng research song song (Qwen3Guard; Granite Guardian; ShieldGemma + Llama Guard; guard đa ngôn ngữ 2025–2026; classifier chuyên prompt injection; cộng đồng/Kaggle/X/Facebook/nhóm Việt Nam) và kiểm chứng độc lập các điểm then chốt bằng HF Hub API và đọc trực tiếp blog/model card (đặc biệt: blog Qwen3Guard liệt kê Vietnamese — xác minh trực tiếp ngày 23/11/2026; license các ứng viên top xác minh qua frontmatter README; tham số qua HF API).*
