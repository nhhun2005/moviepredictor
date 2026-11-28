# MoviePredict

Web dự đoán doanh thu phim và khả năng HOT. `fe/` dùng React + Vite; `be/` dùng FastAPI + Scikit-learn.

## Chạy giao diện

Yêu cầu Node.js 22.12+ (đã kiểm tra với Node 24).

```powershell
cd D:\lienquantoiduan\dudoanphim\fe
npm ci
npm run dev
```

Mở http://127.0.0.1:5173. Giao diện có thể mở khi backend chưa chạy, nhưng chỉ dự đoán khi API và model sẵn sàng.

## Chạy backend

Repo không chứa các file model/dữ liệu lớn. Bổ sung đúng các artifact của nhóm ML:

```text
be/models/revenue_model_final_director_history.pkl
be/models/hot_model_final_director_history.pkl
be/data/movies_clean.csv
```

Hai file `schema.json`, `model_info_director_history.json` đã có trong repo. Dùng Python 3.12 theo môi trường backend đã công bố:

```powershell
cd D:\lienquantoiduan\dudoanphim\be
py -3.12 -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Vite tự chuyển `/backend/*` tới `http://127.0.0.1:8000/*`, không cần sửa CORS để chạy local. Nếu backend chạy nơi khác, xem [cấu hình frontend](fe/README.md). Xem chi tiết backend trong [be/README.md](be/README.md).

### Môi trường local đã thiết lập

Ba artifact đã được chép vào đúng thư mục trên máy này và vẫn được Git ignore. `be/.venv` dùng Python 3.11 sẵn có trên máy với đúng các phiên bản thư viện trong `requirements-dev.txt`; toàn bộ 97 test, gồm tích hợp model thật, đã chạy qua. Khi mở lại dự án, chạy backend bằng môi trường này, không dùng Python global (khác phiên bản Scikit-learn):

```powershell
cd D:\lienquantoiduan\dudoanphim\be
.\.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Đã kiểm tra dự đoán thật từ giao diện qua Vite proxy tới FastAPI.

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
