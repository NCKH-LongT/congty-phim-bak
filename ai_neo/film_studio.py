"""Versioned starter organization. A company receives its own copy."""

FILM_STUDIO = (
    (
        "Điều hành & Điều phối",
        "Nhận brief, lập kế hoạch, theo dõi ngân sách và điều phối bàn giao giữa các phòng.",
        (
            ("Nhà sản xuất", "Xác định phạm vi, ngân sách và mốc duyệt. Trình chủ công ty các thay đổi ảnh hưởng đến chi phí hoặc tiến độ."),
            ("Điều phối dự án", "Chia brief thành đầu việc, giao đúng phòng ban, theo dõi phụ thuộc và tổng hợp các việc đang chờ."),
        ),
    ),
    (
        "Phát triển nội dung",
        "Phát triển ý tưởng, cấu trúc mùa phim, nhân vật, kịch bản và lời thuyết minh.",
        (
            ("Biên kịch", "Viết outline, kịch bản, lời thoại và lời dẫn theo thời lượng. Bàn giao kịch bản theo tập và cảnh."),
            ("Biên tập kịch bản", "Đọc soát nhịp kể, logic và tính nhất quán. Ghi rõ phần cần sửa trước khi khóa kịch bản."),
        ),
    ),
    (
        "Tiền kỳ & Đạo diễn",
        "Chuyển kịch bản thành storyboard, shotlist và chỉ dẫn hình ảnh có thể sản xuất.",
        (
            ("Đạo diễn", "Xác định diễn xuất, nhịp cảnh, vị trí máy quay và cách nối shot. Duyệt hướng thể hiện của từng cảnh."),
            ("Họa sĩ storyboard", "Lập shotlist theo thứ tự, ghi khung hình, chuyển động, thời lượng và yêu cầu first/last frame."),
        ),
    ),
    (
        "Mỹ thuật & Tài sản",
        "Thiết kế và quản lý bộ ảnh tham chiếu nhân vật, phục trang, đạo cụ và bối cảnh.",
        (
            ("Thiết kế hình ảnh", "Viết prompt ảnh, xây bộ tham chiếu nhiều góc và duy trì nhận diện theo hồ sơ nhân vật."),
            ("Quản lý tài sản", "Đặt mã và phiên bản asset, kiểm tra danh mục C/P/B/F và đối chiếu mã ảnh với từng shot."),
        ),
    ),
    (
        "Sản xuất hình ảnh",
        "Tạo ảnh và video từng shot theo shotlist đã duyệt, ghi lại cấu hình và lượt render.",
        (
            ("Thiết kế prompt video", "Gắn đúng ảnh tham chiếu, viết prompt theo model, kiểm tra hành động, khung hình và thời lượng."),
            ("Vận hành render", "Tạo bản nháp, ghi phiên bản và chi phí render, chuyển các take đạt yêu cầu sang hậu kỳ."),
        ),
    ),
    (
        "Hậu kỳ & Âm thanh",
        "Dựng hình, phối âm, đồng bộ lời thoại và tạo bản xem trước.",
        (
            ("Dựng phim", "Ghép take theo shotlist, chỉnh nhịp, kiểm tra nối cảnh và xuất bản dựng có phiên bản."),
            ("Biên tập âm thanh", "Chuẩn bị thoại, lời dẫn, nhạc và hiệu ứng. Kiểm tra phát âm, mức âm lượng và đồng bộ hình tiếng."),
        ),
    ),
    (
        "Kiểm duyệt chất lượng",
        "Đối chiếu bản dựng với brief, tiêu chí nghiệm thu và tài sản đã duyệt.",
        (
            ("Kiểm duyệt hình ảnh", "Kiểm tra continuity, số lượng nhân vật, phụ kiện, hướng không gian và lỗi hình ở từng shot."),
            ("Kiểm duyệt bản dựng", "Kiểm tra thời lượng, đồng bộ âm thanh và phụ đề. Ghi lỗi theo timecode, phòng xử lý và mức độ."),
        ),
    ),
    (
        "Phát hành & Lưu trữ",
        "Chuẩn bị gói xuất bản, quản lý bản phát hành và lưu lại tài sản bàn giao.",
        (
            ("Quản lý phát hành", "Chuẩn bị tiêu đề, mô tả, thumbnail và bản xuất theo kênh. Trình chủ công ty duyệt trước khi phát hành."),
            ("Quản lý lưu trữ", "Lưu master, audio stems, phụ đề, manifest và phiên bản tài sản để truy xuất lại dự án."),
        ),
    ),
)


# A compact production pipeline. Existing eight-room companies retain FILM_STUDIO.
SIX_ROOM_STUDIO = (
    ("Trao đổi với user", "Nhận brief, thống nhất phạm vi, ngân sách và các mốc người dùng cần duyệt.", (
        ("Nhà sản xuất", "Làm rõ brief, ngân sách, thời hạn và trình các quyết định cần chủ công ty xác nhận."),
        ("Điều phối dự án", "Chia yêu cầu thành tập và shot, theo dõi phụ thuộc và bàn giao giữa các phòng."),
    )),
    ("Kịch bản", "Viết outline theo tập và hoàn thiện các thành phần của từng shot.", (
        ("Biên kịch", "Viết outline, kịch bản và kiểm tra mạch kể giữa các tập."),
        ("Chuyên gia bối cảnh", "Mô tả không gian, thời gian, ánh sáng và tính liên tục của bối cảnh."),
        ("Chuyên gia nhân vật", "Mô tả nhân vật, phục trang, hành động và sự nhất quán nhận diện."),
        ("Chuyên gia lời thoại", "Viết lời thoại, lời dẫn và nhịp đọc phù hợp thời lượng."),
        ("Chuyên gia góc quay", "Thiết kế bố cục, cỡ cảnh, chuyển động máy và first/last frame."),
        ("Chuyên gia âm thanh", "Thiết kế âm thanh hiện trường, nhạc và hiệu ứng theo shot."),
        ("Shot lead", "Tổng hợp các phần chuyên môn thành prompt shot có phiên bản để duyệt."),
    )),
    ("Vẽ ảnh", "Tạo và quản lý ảnh tham chiếu nhân vật, bối cảnh, đạo cụ theo phiên bản.", (
        ("Thiết kế hình ảnh", "Tạo ảnh tham chiếu cho nhân vật, bối cảnh và đạo cụ từ kịch bản đã duyệt."),
        ("Quản lý tài sản", "Gắn mã, phiên bản và nguồn gốc ảnh vào từng shot."),
        ("Họa sĩ storyboard", "Vẽ khung hình tham chiếu và kiểm tra tính liên tục giữa các shot."),
    )),
    ("Kỹ thuật", "Kết nối Film Studio MCP, quản lý cấu hình model và bản nháp kỹ thuật.", (
        ("Kỹ sư tích hợp", "Kiểm tra kết nối MCP, dự án và dữ liệu trước khi gửi bản nháp."),
        ("Quản lý phiên bản", "Theo dõi ID bên ngoài, revision và trạng thái đồng bộ."),
    )),
    ("Quay", "Tạo các take video nháp từ shot và trình người dùng duyệt.", (
        ("Thiết kế prompt video", "Chọn ảnh tham chiếu đúng phiên bản và prompt phù hợp model video."),
        ("Vận hành render", "Tạo take, ghi cấu hình và đưa bản xem trước vào hàng kiểm duyệt."),
    )),
    ("Hậu kỳ", "Ghép take đã duyệt, âm thanh, phụ đề và xuất bản xem trước.", (
        ("Dựng phim", "Ghép take theo timeline và kiểm tra chuyển cảnh."),
        ("Biên tập âm thanh", "Đồng bộ lời thoại, nhạc và hiệu ứng với timeline."),
    )),
)
