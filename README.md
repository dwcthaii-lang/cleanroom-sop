# SOP Phòng sạch

Web app chạy **hoàn toàn trên máy bạn** (chỉ mở ở `127.0.0.1`), đọc video hướng dẫn thiết bị phòng sạch và tạo tài liệu hướng dẫn thao tác (SOP) song ngữ Anh–Việt: bảng các bước có ảnh chụp từng thời điểm, trạng thái màn hình/đèn báo/thông số cần kiểm tra, cảnh báo, bảng thuật ngữ có nguồn tham khảo. Bạn sửa trực tiếp trên giao diện và xuất ra HTML (nhúng ảnh, xem tốt trên điện thoại) hoặc Markdown.

Toàn bộ miễn phí: nhận dạng giọng nói chạy trên CPU của bạn, phần đọc ảnh và tổng hợp dùng **Gemini API free tier**, tra thuật ngữ qua DuckDuckGo.

---

## 1. Cài đặt trên Windows 10/11 (lần đầu, khoảng 10 phút)

Mở **PowerShell** (bấm Start, gõ `powershell`) và chạy lần lượt:

```powershell
# 1) Python 3.12 và ffmpeg (bỏ qua nếu đã có)
winget install -e --id Python.Python.3.12
winget install -e --id Gyan.FFmpeg
winget install -e --id Git.Git
```

**Đóng PowerShell và mở lại** (để PATH nhận ffmpeg/python), rồi:

```powershell
# 2) Tải mã nguồn về, ví dụ vào thư mục Documents
cd $HOME\Documents
git clone https://github.com/dwcthaii-lang/cleanroom-sop.git
cd cleanroom-sop

# 3) Cài thư viện + kiểm tra môi trường
.\setup.bat
```

`setup.bat` tạo môi trường ảo `.venv`, cài thư viện trong `requirements.txt` và chạy `scripts\check_env.py`. Kết quả cuối phải là **SẴN SÀNG**; mục nào báo `[LỖI]` thì làm theo gợi ý ngay dòng đó.

> Nếu `pip` báo lỗi khi cài `faster-whisper`/`ctranslate2`, cài thêm Microsoft Visual C++ Redistributable: `winget install -e --id Microsoft.VCRedist.2015+.x64` rồi chạy lại `setup.bat`.

### Lấy Gemini API key (miễn phí, không cần thẻ)

1. Vào <https://aistudio.google.com/apikey>, đăng nhập Google, bấm **Create API key**.
2. Mở app → **Cài đặt** → dán key → **Lưu cài đặt** → **Kiểm tra kết nối**.

Key chỉ lưu trong `data\settings.json` trên máy bạn. Lưu ý: với free tier, Google có thể dùng dữ liệu gửi lên để cải thiện sản phẩm, nên đừng dùng cho video có thông tin mật.

## 2. Chạy

`setup.bat` tạo sẵn 2 biểu tượng trên Desktop (nếu thiếu, bấm đúp `create_shortcut.bat`):

- **SOP Phong sach**: mở app. Cửa sổ đen chạy thu nhỏ dưới thanh taskbar, trình duyệt tự mở <http://127.0.0.1:8765> khi sẵn sàng. Bấm lại khi app đang chạy thì chỉ mở trình duyệt. Đóng cửa sổ đen = tắt app.
- **Cap nhat SOP Phong sach**: tắt app cũ, tải bản mới (`git pull`), cài thư viện mới nếu có, rồi mở lại app.

Lần đầu xử lý video, app tải mô hình nhận dạng giọng nói (`small` ≈ 480 MB) về `%USERPROFILE%\.cache\huggingface`, các lần sau không tải lại.

## 3. Cách dùng

1. **Thư viện video** → dán đường dẫn file hoặc thư mục (ví dụ `C:\Users\ban\Videos\cleanroom`) → **Thêm**. Hoặc **Duyệt thư mục…** / **Tải file lên…**. Video được đọc tại chỗ, không sao chép.
2. Mở video → **Xử lý video**. Thanh tiến độ cho biết đang ở bước nào; **Nhật ký** ghi chi tiết.
3. Khi xong, tab **Các bước SOP** hiện bảng: bấm `▶ 00:12` để phát video đúng bước đó; danh sách bước bên trái tự tô sáng theo video đang phát.
4. Sửa trực tiếp mọi ô chữ (tự lưu sau 0,7 s). Thêm/xoá/đổi thứ tự bước, thêm lưu ý, đổi ảnh: chọn một bước, sang tab **Khung hình**, bấm **Gán**.
5. **Xuất**: nút **Export** tạo 1 file `.md` duy nhất chứa toàn bộ kết quả: SOP với mốc thời gian `[bắt đầu – kết thúc]` của từng bước, ảnh nhúng sẵn, bằng chứng 3 nguồn, phụ lục quan sát từng khung hình và lời thoại đầy đủ có timestamp (mở tốt bằng VS Code, Typora, Obsidian). Ngoài ra: `HTML` (1 file, ảnh nhúng sẵn, mở trên điện thoại/máy tính bảng hoặc in), `Markdown (.zip)` (`sop.md` + thư mục `images/`), `JSON`. **Xem / In** mở bản in ngay trong trình duyệt (Ctrl+P → Save as PDF).

Bản AI tạo và bản bạn sửa lưu riêng. Chạy lại AI không ghi đè chỗ bạn sửa; **Khôi phục bản AI** đưa về bản gốc (bản sửa vẫn được giữ dự phòng).

**Mẹo:** nếu video tải từ YouTube có file phụ đề, đặt cùng tên cạnh video (`video.mp4` + `video.srt`/`video.en.vtt`). App dùng phụ đề thay cho nhận dạng giọng nói, nhanh và chính xác hơn.

## 4. Pipeline xử lý

| Bước | Làm gì | Ghi chú |
|---|---|---|
| Đọc thông tin video | ffprobe; nếu là mkv/HEVC… thì tạo bản proxy H.264 chỉ để phát trên trình duyệt | ảnh luôn lấy từ file gốc |
| Tách âm thanh | ffmpeg → WAV 16 kHz | |
| Nhận dạng giọng nói | faster-whisper trên CPU, có timestamp từng từ | hoặc dùng phụ đề có sẵn |
| Tìm mốc thay đổi | 4 nguồn: (1) chuyển cảnh toàn khung của ffmpeg; (2) **thay đổi cục bộ** trên lưới 8×8 ở 4 khung/giây: đổi màu/độ sáng (đèn LED) và đổi chữ/số (màn hình); (3) **câu nói có động từ thao tác**, con số + đơn vị, từ cảnh báo (Anh + Việt); (4) khung dự phòng mỗi 10 s. Ô sáng–tối lặp lại ≥3 lần trong 2 s được đánh dấu **nhấp nháy** | thay đổi đèn/số chỉ chiếm vài ô nên điểm chuyển cảnh toàn khung bỏ sót, vì vậy cần (2) |
| Trích khung hình | Chọn khung nét nhất quanh mỗi mốc (với mốc "thay đổi" chỉ tìm *sau* thời điểm đổi), trích **độ phân giải gốc**, loại trùng theo cả cấu trúc lẫn màu | `data/cache/<id>/keyframes/t_000012_000.jpg` |
| Phân tích 3 nguồn | Gemini nhận khung hình + lời nói quanh mốc, ghi riêng (a) lời nói, (b) chữ/thông số/đèn trên ảnh, (c) thao tác tay, rồi gộp khi hai nguồn bổ sung nhau và ghi rõ khi mâu thuẫn. Vùng màn hình chữ quá nhỏ được **cắt và phóng to** gửi lại một lần | gộp 4 khung/request để tiết kiệm quota |
| Tra cứu thuật ngữ | Gom thuật ngữ chưa rõ → tìm DuckDuckGo → Gemini chọn nghĩa đúng ngữ cảnh video. Chỉ giữ link có thật trong kết quả tìm kiếm; thiếu nguồn thì ghi `[cần bổ sung]` | lưu chung giữa các video |
| Tổng hợp SOP | Gemini viết SOP theo schema, kiểm tra hợp lệ | `docs/sop_schema.json` |

Mỗi bước lưu kết quả vào `data/cache/<id>/` kèm khoá (hash) của đầu vào + cài đặt. Mở lại video thì đọc từ cache; đổi cài đặt của bước nào thì chỉ chạy lại từ bước đó. Phân tích bị ngắt giữa chừng (tắt máy, hết quota) sẽ **chạy tiếp** từ lô khung hình chưa xong.

### Cấu trúc SOP (JSON)

`general` (thiết bị, model, mục đích, tóm tắt, an toàn: PPE / điều kiện tiên quyết / cảnh báo bắt buộc) · `glossary[]` (term, vi, giải thích Anh–Việt, thời điểm xuất hiện, nguồn) · `sections[]` với `kind` = preparation / operation / **shutdown** / **standby** / troubleshooting, mỗi `steps[]` gồm `no, t_start, keyframes[], action{en,vi}, checks{screen_text[], parameters[], indicators[{name,color,state}]}, notes[{type,en,vi}], evidence{speech,screen,action}, confidence` · `open_questions[]`. Đầy đủ: [`docs/sop_schema.json`](docs/sop_schema.json).

## 5. Giới hạn của free tier và thời gian xử lý

- Google không công bố cố định hạn mức free; xem hạn mức thật của bạn tại <https://aistudio.google.com/rate-limit>. App mặc định 8 request/phút, gặp lỗi 429 thì tự chờ và thử lại; hết quota trong ngày thì chuyển sang mô hình dự phòng (`Cài đặt`).
- Google đổi tên mô hình free khá thường xuyên. Nếu nhật ký báo "Không tìm thấy mô hình", sửa tên ở **Cài đặt** theo danh sách trong AI Studio.
- Ước tính với laptop i5-12500H: video 15 phút mất khoảng 10–25 phút (nhận dạng giọng nói `small` vài phút, phần còn lại chủ yếu là chờ giới hạn request).

## 6. Xử lý sự cố

| Triệu chứng | Cách xử lý |
|---|---|
| `Không tìm thấy ffmpeg` | `winget install -e --id Gyan.FFmpeg`, đóng mở lại cửa sổ lệnh |
| Lỗi 429 liên tục | Giảm *request/phút*, tăng *số khung mỗi request*, hoặc để hôm sau chạy tiếp (cache giữ nguyên) |
| API key không hợp lệ | Tạo key mới ở AI Studio, dán lại ở Cài đặt |
| Bỏ sót đèn/số đổi | Giảm *Ngưỡng đổi màu/độ sáng cục bộ* (ví dụ 12), rồi **Chạy lại từ bước → Tìm mốc thay đổi** |
| Quá nhiều khung trùng | Tăng ngưỡng chuyển cảnh lên 0.12–0.15 |
| Nhận dạng giọng nói sai thuật ngữ | Chọn ngôn ngữ cố định (en/vi) và model `medium`, hoặc dùng file phụ đề |
| Video không phát trên trình duyệt | App tự tạo proxy H.264; nếu vẫn lỗi, chạy lại từ bước *Đọc thông tin video* |

## 7. Dành cho phát triển

```bash
# backend tests (dùng provider offline 'mock', không cần mạng)
.venv/bin/python -m pytest -q backend/tests
# tạo video mẫu 40 s có màn hình đổi số, đèn đổi màu/nhấp nháy, chuyển cảnh
.venv/bin/python scripts/make_sample_video.py data/sample_panel.mp4
# frontend (chỉ cần khi sửa giao diện; bản build đã có sẵn trong frontend/dist)
cd frontend && npm install && npm run dev      # http://localhost:5173, proxy /api -> 8765
npm run build
```

Cấu trúc: `backend/app/pipeline/` (media, stt, candidates, keyframes, analyze, terms, synthesize, runner), `backend/app/providers/` (gemini, mock), `backend/app/export.py`, `frontend/src/`.
