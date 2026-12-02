# MoviePredict frontend

Giao diện React 19 + Vite, hỗ trợ tiếng Việt và tiếng Anh, responsive cho desktop/tablet/mobile. Bộ chọn ngôn ngữ ở thanh trên ghi nhớ lựa chọn trên trình duyệt, đổi cả form, lỗi, kết quả và lịch sử mà không thay đổi dữ liệu gửi API.

## Khởi chạy

```powershell
npm ci
npm run dev
```

Mở http://127.0.0.1:5173. Node.js 22.12+; đã kiểm tra với Node 24.

## Chức năng

- Form: tên phim tùy chọn, ngân sách, thời lượng, tháng/năm phát hành, hãng, đạo diễn chính, một diễn viên đại diện, nhiều thể loại.
- Danh mục từ API; nhập tự do hãng/đạo diễn/diễn viên ngoài danh sách vẫn được hỗ trợ.
- Doanh thu USD năm 2010, xác suất HOT và nhãn phân loại độc lập từ backend.
- Mức hiển thị xác suất HOT (`src/lib/hotLevel.js`) chia thành 3 khoảng cố định để đọc nhanh trên giao diện: `Thấp` (`<30%`), `Trung bình` (`30–<70%`), `Cao` (`≥70%`). Đây là quy ước trình bày UI, không phải ngưỡng hiệu chỉnh (calibrated) hay tối ưu theo dữ liệu, và không ảnh hưởng tới quyết định `is_hot` từ backend.
- Loading, kiểm tra đầu vào, lỗi theo trường (422), model chưa sẵn sàng (503), mất kết nối và kết nối lại.
- Lưu tối đa 20 kết quả thành công trong localStorage của trình duyệt này; xem lại và tải JSON.
- Thông tin mẫu chỉ điền form; không tạo kết quả dự đoán giả.
- Nút Dark/Light nằm bên trái menu ngôn ngữ, ghi nhớ chế độ trên trình duyệt. Light mode dùng nền trắng kem và chữ nâu đậm; form, bảng kết quả, lịch sử và menu có bảng màu riêng. Đổi chế độ không xóa thông tin phim hoặc kết quả đang xem.
- Điều hướng gồm Dự đoán phim và Lịch sử dự đoán. Giao diện dùng dải vàng–cam–đỏ trên nền tối, kể cả đồng hồ HOT. Menu ngôn ngữ tùy chỉnh hỗ trợ bàn phím, đóng bằng Escape hoặc khi bấm ra ngoài. Nhãn HOT vẫn lấy trực tiếp từ backend.

## API

| Endpoint backend | Mục đích |
| --- | --- |
| `GET /health` | Kiểm tra backend hoạt động |
| `GET /ready` | Kiểm tra model sẵn sàng |
| `GET /api/v1/metadata` | Danh mục được backend hỗ trợ |
| `POST /api/v1/predictions` | Dự đoán doanh thu và HOT |

Trong môi trường dev/preview, Vite proxy `/backend` tới backend và bỏ tiền tố này. Mặc định backend là `http://127.0.0.1:8000`. Có thể tạo `.env.local` từ `.env.example`:

```dotenv
API_PROXY_TARGET=http://127.0.0.1:8000
```

Frontend gửi đúng 8 trường của `PredictionRequest`: `company`, `director`, `actor`, `budget_adj`, `runtime`, `release_month`, `release_year`, `genres`. Các trường số được gửi dưới dạng JSON number; tên phim chỉ lưu trên trình duyệt. Thể loại hiển thị tiếng Việt nhưng gửi giá trị tiếng Anh theo schema.

`budget_adj` phải là USD đã điều chỉnh lạm phát về năm 2010. Frontend không tự chuyển tiền tệ, điều chỉnh CPI hay áp dụng log. Doanh thu nhận từ API cũng đã chuyển khỏi thang log. Không tính `is_hot` từ doanh thu hoặc tự đặt ngưỡng xác suất; dùng trực tiếp kết quả của backend.

Khi API chưa kết nối, dùng `src/data/catalog.json` sao từ `be/models/schema.json` làm danh mục chuẩn bị form. Không cho gửi dự đoán cho tới khi `/health`, `/ready`, `/api/v1/metadata` đều thành công. Khi schema thay đổi, cập nhật catalog dự phòng; danh mục API luôn được ưu tiên lúc online.

## Build và triển khai

```powershell
npm run build
npm run preview
```

Build xuất trong `dist/`. Máy chủ production phải proxy `/backend/*` tới FastAPI (bỏ tiền tố `/backend`), hoặc đặt trước lúc build:

```dotenv
VITE_API_BASE_URL=https://api.example.com
```

Nếu khác origin, cấu hình backend `CORS_ORIGINS=["https://frontend.example.com"]`. `API_PROXY_TARGET` chỉ dùng với Vite dev/preview, không tự tạo proxy trên hosting tĩnh. Biến `VITE_*` là cấu hình công khai.

Font Be Vietnam Pro tải qua Google Fonts; có fallback sans-serif khi không truy cập mạng.

## Kiểm tra

```powershell
npm test
npm run lint
npm run build
```

Unit tests kiểm tra JSON contract, quy tắc đầu vào, ánh xạ lỗi 422/503 và tính độc lập của nhãn HOT. Đã kiểm tra trình duyệt các luồng form, response, lịch sử, xuất file, lỗi, phục hồi kết nối và responsive 360–1440px bằng phản hồi API kiểm thử. Sau khi bổ sung hai `.pkl` và `movies_clean.csv` vào máy local, đã kiểm tra dự đoán thật từ giao diện qua Vite proxy tới FastAPI; toàn bộ 97 test backend, gồm các bài tích hợp model thật, đã chạy qua. Các artifact vẫn được Git ignore và cần bổ sung riêng trên máy khác.
