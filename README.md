# MoviePredict

Web dự đoán doanh thu phim và khả năng HOT. `fe/` dùng React + Vite; `be/` dùng FastAPI + Scikit-learn.

## Chạy PostgreSQL và API bằng Docker

Từ thư mục gốc, đặt `movies_clean.csv` vào `be/data/`, rồi chạy:

```sh
docker compose up -d --build
docker compose logs -f backend
```

API nghe ở `http://127.0.0.1:8000`, PostgreSQL ở `127.0.0.1:5432`. Lần đầu chạy, backend nhập dữ liệu từ `movies_clean.csv`, cùng `tmdb_content.csv` và `movielens_links_matched.csv` nếu có trong cùng thư mục. Mỗi CSV chỉ được nhập một lần vào volume `postgres_data`. `docker compose down` giữ dữ liệu.

Chạy giao diện theo hướng dẫn bên dưới. Trong tab **Dữ liệu train**, nhập thông tin phim và doanh thu thực tế đã quy về USD năm 2010, rồi chọn **Lưu vào tập train**. Nút **Xuất toàn bộ CSV train** tải `movies_train.csv` với các cột theo thứ tự của `movies_clean.csv`, gồm dữ liệu train ban đầu và phim vừa thêm. Các tính năng nhập và xuất hoạt động khi chưa có hai tệp model `.pkl`.

## Chạy giao diện

Yêu cầu Node.js 22.12+ (đã kiểm tra với Node 24).

```powershell
cd fe
npm ci
npm run dev
```

Mở http://127.0.0.1:5173. Giao diện có thể mở khi backend chưa chạy, nhưng chỉ dự đoán khi API và model sẵn sàng.

## Chạy backend

Phần này dành cho khi chạy API trực tiếp bằng Python. Nếu đã chạy service `backend` qua Compose, có thể bỏ qua. Để dùng PostgreSQL từ API chạy bằng Python, chạy `docker compose up -d db` ở thư mục gốc, rồi đặt `DATABASE_URL` theo `be/.env.example`.

Repo không chứa các file model/dữ liệu lớn. Bổ sung đúng các artifact của nhóm ML:

```text
be/models/revenue_model_final_director_history.pkl
be/models/hot_model_final_director_history.pkl
be/data/movies_clean.csv
```

Hai file `schema.json`, `model_info_director_history.json` đã có trong repo. Dùng Python 3.12 theo môi trường backend đã công bố:

```powershell
cd be
py -3.12 -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Vite tự chuyển `/backend/*` tới `http://127.0.0.1:8000/*`, không cần sửa CORS để chạy local. Nếu backend chạy nơi khác, xem [cấu hình frontend](fe/README.md). Xem chi tiết backend trong [be/README.md](be/README.md).

## Kiểm tra

```powershell
cd fe
npm test
npm run lint
npm run build
```

Backend unit tests có thể chạy khi chưa có model. Bài kiểm tra tích hợp model thật cần đủ ba artifact kể trên:

```powershell
cd be
python -m pytest tests/test_feature_builder.py tests/test_director_history.py tests/test_prediction_api.py tests/test_model_loader.py -q
```
