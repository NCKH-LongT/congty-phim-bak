"""Selectable OpenAI-compatible model templates; never contains credentials."""

PRESETS = (
    ("Ollama", "Qwen3 1.7B · Liêm's nội bộ", "http://ollama:11434/v1", "qwen3:1.7b", "text", "", "Có sẵn trong Docker · chạy cục bộ"),
    ("Ollama", "Qwen3 0.6B", "http://ollama:11434/v1", "qwen3:0.6b", "text", "", "Cần chạy ollama pull qwen3:0.6b"),
    ("Ollama", "Llama 3.2 1B", "http://ollama:11434/v1", "llama3.2:1b", "text", "", "Cần chạy ollama pull llama3.2:1b"),
    ("Ollama", "Gemma 3 1B", "http://ollama:11434/v1", "gemma3:1b", "text", "", "Cần chạy ollama pull gemma3:1b"),
    ("Gemini", "Gemini 2.5 Flash-Lite · tiết kiệm nhất", "https://generativelanguage.googleapis.com/v1beta/openai", "gemini-2.5-flash-lite", "text", "GEMINI_API_KEY", "Gợi ý: phân loại mail, trích dữ liệu, nháp ngắn · Google chỉ mở cho tài khoản đã từng dùng dòng 2.5"),
    ("Gemini", "Gemini 3.1 Flash-Lite · tác vụ nhẹ", "https://generativelanguage.googleapis.com/v1beta/openai", "gemini-3.1-flash-lite", "text", "GEMINI_API_KEY", "Gợi ý: tóm tắt, dịch, chuẩn hóa JSON · lịch ngừng sớm nhất 07/05/2027"),
    ("Gemini", "Gemini 3.1 Flash Lite Image · bối cảnh/đạo cụ", "https://generativelanguage.googleapis.com/v1beta", "gemini-3.1-flash-lite-image", "image", "GEMINI_API_KEY", "PNG 1K · ảnh đầu ra $0.0336 + đầu vào · dự trù $0.05/ảnh · cần key có billing"),
    ("Gemini", "Gemini 3.5 Flash-Lite", "https://generativelanguage.googleapis.com/v1beta/openai", "gemini-3.5-flash-lite", "text", "GEMINI_API_KEY", "Gợi ý: brief, phân rã việc, gói prompt · lựa chọn thay thế khi model cũ không khả dụng"),
    ("Gemini", "Gemini 3.8 Flash", "https://generativelanguage.googleapis.com/v1beta/openai", "gemini-3.8-flash", "text", "GEMINI_API_KEY", "Cần API key Google · kiểm tra giá trước khi dùng"),
    ("Grok", "Grok 4.7", "https://api.x.ai/v1", "grok-4.7", "text", "XAI_API_KEY", "Cần API key xAI · có tính phí"),
    ("Grok", "Grok Imagine Image 2.0", "https://api.x.ai/v1", "grok-imagine-image-2.0", "image", "XAI_API_KEY", "Tạo ảnh · cần API key xAI · có tính phí"),
    ("Groq", "GPT-OSS 20B trên Groq", "https://api.groq.com/openai/v1", "openai/gpt-oss-20b", "text", "GROQ_API_KEY", "Cần API key Groq · có hạn mức miễn phí"),
    ("OpenRouter", "Qwen3 30B A3B Instruct · tiết kiệm", "https://openrouter.ai/api/v1", "qwen/qwen3-30b-a3b-instruct-2507", "text", "OPENROUTER_API_KEY", "Nháp kịch bản, báo cáo, xử lý theo skill · chỉ văn bản · có phí · giá vào từ $0.09, dự trù $0.10 theo provider"),
    ("OpenRouter", "Qwen3.7 Flash · công việc hằng ngày", "https://openrouter.ai/api/v1", "qwen/qwen3.7-flash", "text", "OPENROUTER_API_KEY", "Văn bản, đọc ảnh/video · giá tăng từ 32.000 và 256.000 token đầu vào · không sinh ảnh"),
    ("OpenRouter", "Claude Haiku 5.5 · kiểm tra và cải tiến skill", "https://openrouter.ai/api/v1", "anthropic/claude-haiku-5.5", "text", "OPENROUTER_API_KEY", "Văn bản, đọc ảnh · giá tăng từ 100.000 token đầu vào · lựa chọn thay thế thủ công"),
    ("OpenRouter", "Gemini 3.8 Flash · phó giám đốc", "https://openrouter.ai/api/v1", "google/gemini-3.8-flash", "text", "OPENROUTER_API_KEY", "Model riêng cho điều phối/cải tiến khó · dùng key OpenRouter · dự trù có tính giá Vertex · không sinh ảnh"),
    ("OpenRouter", "DeepSeek V3.2 · tích hợp và JSON", "https://openrouter.ai/api/v1", "deepseek/deepseek-v3.2", "text", "OPENROUTER_API_KEY", "Tác vụ kỹ thuật, phân tích dữ liệu · văn bản · $0.26/$0.38 mỗi 1M token"),
    ("OpenRouter", "Qwen3 235B Instruct · kịch bản nâng cao", "https://openrouter.ai/api/v1", "qwen/qwen3-235b-a22b-2507", "text", "OPENROUTER_API_KEY", "Lựa chọn nâng cấp khi nháp cần chất lượng hơn · $0.14/$0.80 mỗi 1M token"),
    ("OpenRouter", "Qwen3 Coder · công cụ và mã nguồn", "https://openrouter.ai/api/v1", "qwen/qwen3-coder", "text", "OPENROUTER_API_KEY", "Chỉ bật khi cần tác vụ lập trình · $0.30/$1.00 mỗi 1M token"),
    ("OpenRouter", "Bộ định tuyến model miễn phí", "https://openrouter.ai/api/v1", "openrouter/free", "text", "OPENROUTER_API_KEY", "50 lượt/ngày; đã mua từ $10 credit: 1.000 lượt/ngày · 20 lượt/phút · không bảo đảm model cố định"),
)
