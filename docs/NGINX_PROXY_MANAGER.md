# Nginx Proxy Manager cho congty.tiemnet.fun

## Cấu hình đúng với server hiện tại

Danh sách container build `ci-22` cho thấy:

- `ai-neo-prod-web-1` healthy, publish **`127.0.0.1:18081 → 8000`**.
- `nginx-proxy-manager` chạy trong container riêng, publish cổng 80/443.
- Cổng host 18080 thuộc `ahbi-fe-staging`, không phải Liêm Studio.

Địa chỉ `127.0.0.1` trong container Nginx Proxy Manager là chính container đó. Vì vậy upstream `127.0.0.1:18081` chỉ dùng được với proxy chạy trực tiếp trên host hoặc dùng host networking. IP public server kèm 18081 cũng không truy cập được binding chỉ nghe loopback này.

Với Nginx Proxy Manager trong Docker, dùng mạng chung để gọi trực tiếp tên container và **cổng nội bộ 8000**. Đây là cách [Nginx Proxy Manager hướng dẫn kết nối các dịch vụ Docker](https://nginxproxymanager.com/advanced-config/#best-practice-use-a-docker-network).

Chạy một lần trên **server production**:

```bash
docker network connect ai-neo-prod_default nginx-proxy-manager
docker exec nginx-proxy-manager curl -fsS http://ai-neo-prod-web-1:8000/healthz
```

Lệnh kiểm tra phải trả `ok`. Nếu lệnh nối mạng báo endpoint đã tồn tại, container đã ở trong mạng đó; tiếp tục kiểm tra HTTP.

Trong **Hosts → Proxy Hosts → Add/Edit Proxy Host**:

| Trường | Giá trị |
| --- | --- |
| Domain Names | `congty.tiemnet.fun` |
| Scheme | `http` |
| Forward Hostname / IP | `ai-neo-prod-web-1` |
| Forward Port | `8000` |
| Cache Assets | Tắt |
| SSL | Chọn/cấp certificate cho `congty.tiemnet.fun`, bật Force SSL |

Không nhập `http://` vào ô Hostname. Cổng `8000` ở đây thuộc container web; không chiếm cổng 8000 của máy host và không xung đột với các ứng dụng khác. Binding host `18081` giữ nguyên để Jenkins kiểm tra.

## Giữ mạng khi tạo lại Nginx Proxy Manager

`docker network connect` được giữ khi restart container, nhưng cần khai báo trong Compose của **Nginx Proxy Manager** để tồn tại qua lần tạo lại container. Bổ sung mạng sau vào service NPM đang có; giữ các mạng hiện tại để NPM tiếp tục truy cập database/upstream khác:

```yaml
services:
  app: # Thay bằng tên service Nginx Proxy Manager trong Compose của bạn.
    networks:
      - default # Giữ các mạng hiện tại khác nếu có.
      - liem_studio

networks:
  liem_studio:
    external: true
    name: ai-neo-prod_default
```

Mạng `ai-neo-prod_default` do pipeline Liêm Studio tạo. Triển khai Liêm Studio trước khi tạo lại NPM với cấu hình này. Các lần Jenkins cập nhật web giữ tên `ai-neo-prod-web-1`; không cấu hình upstream bằng IP container vì IP có thể đổi.

## Xác định điểm lỗi

Chạy trên server:

```bash
# 1. Web qua cổng host: phải trả ok.
curl -fsS http://127.0.0.1:18081/healthz
# 2. Web từ Nginx Proxy Manager: phải trả ok.
docker exec nginx-proxy-manager curl -fsS http://ai-neo-prod-web-1:8000/healthz
# 3. Qua domain: phải trả ok sau khi lưu Proxy Host/SSL.
curl -fsS https://congty.tiemnet.fun/healthz
```

Nếu bước 1 thành công nhưng bước 2 lỗi, kiểm tra mạng Docker/tên upstream. Nếu bước 2 thành công nhưng domain vẫn 502, kiểm tra Proxy Host đã lưu, DNS và proxy phía trước NPM. HTTP `303` từ `/` tới `/login` là chuyển hướng đăng nhập bình thường; `/login` trả 200.

## Phân biệt với Film Studio

Liêm Studio gọi `https://ai-film.tiemnet.fun/mcp` qua HTTPS. Không đổi URL này thành upstream Docker của Liêm Studio. Container web ai-film trong log là `filmstudio-prod-web-1`, cổng **nội bộ 43180**, binding host **127.0.0.1:47180**; đó là website khác. OAuth/MCP ai-film hiện dùng cùng domain công khai và do web ai-film chuyển tiếp tới gateway riêng.
