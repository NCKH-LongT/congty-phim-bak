"""Public catalog management and private company activation forms."""
from html import escape as h
from ai_neo.views.layout import csrf_input, layout, workspace_nav


def company_catalog(company_id,items,models,csrf):
    installed={(m['base_url'].rstrip('/'),m['model_name'],m['modality']):m for m in models}
    cards=[]
    for item in items:
        current=installed.get((item['base_url'],item['model_name'],item['modality']))
        missing = current and item['requires_key'] and not current['api_key'] and not current['secret_env']
        state=('⚠ Thiếu API key' if missing else 'Đang bật' if current and current['enabled'] else 'Đã thêm · đang tắt' if current else 'Chưa thêm')
        price=(f"${item['input_cost']:g} / ${item['output_cost']:g} mỗi 1M token vào/ra" if item['pricing_confirmed'] else 'Cần xác nhận giá')
        guide=(f'<p><a href="{h(item["key_url"])}" target="_blank" rel="noopener noreferrer">Hướng dẫn đăng ký và lấy API key ↗</a></p>'
               if item['requires_key'] and item['key_url'] else '<p>Model nội bộ · không cần API key.</p>' if not item['requires_key'] else '')
        cards.append(f'''<details class="panel"><summary><strong>{h(item['name'])}</strong> · {state}</summary>
<p>{h(item['provider'])} · <code>{h(item['model_name'])}</code> · {h(item['modality'])}</p><p>{h(item['note'])}</p><p>{price}</p>{guide}
<form method="post" action="/companies/{h(company_id)}/models/catalog/{h(item['id'])}" class="stack">{csrf_input(csrf)}
<label>API key của công ty<input type="password" name="api_key" maxlength="512" autocomplete="new-password" placeholder="{'Đã có key; để trống để giữ' if current and current['api_key'] else 'Dán key nếu model yêu cầu'}"></label>
<label><input type="checkbox" name="enabled" value="1"{' checked' if current and current['enabled'] else ''}> Kích hoạt để sử dụng</label>
<button>{'Lưu kích hoạt / key' if current else 'Thêm vào công ty'}</button></form></details>''')
    return '<p>Catalog do admin quản lý dùng chung toàn hệ thống. API key, bật/tắt và phân bổ model là riêng từng công ty. Thêm model không gọi thử API.</p>'+''.join(cards)


def editor(item,csrf):
    item=dict(item or {})
    action='/admin/models/'+item['id'] if item.get('id') else '/admin/models'
    fields=''.join(f'<label>{label}<input name="{key}" maxlength="{limit}" value="{h(str(item.get(key,"")))}" required></label>' for key,label,limit in (
        ('provider','Nhà cung cấp',60),('name','Tên hiển thị',80),('base_url','API base URL',300),('model_name','Model ID cụ thể',100)))
    fields+=f'<label>Link hướng dẫn đăng ký API key<input type="url" name="key_url" maxlength="500" value="{h(item.get("key_url", ""))}" placeholder="https://..."></label>'
    fields+=f'<label>Đầu ra<select name="modality"><option value="text">Văn bản / đọc ảnh</option><option value="image"{" selected" if item.get("modality")=="image" else ""}>Tạo ảnh</option></select></label>'
    for key,label in (('input_cost','USD / 1M token vào'),('output_cost','USD / 1M token ra'),('image_unit_cost','USD / ảnh (nếu có)')):
        fields+=f'<label>{label}<input type="number" name="{key}" min="0" step="any" value="{item.get(key) if item.get(key) is not None else ""}"></label>'
    for key,label in (('requires_key','Công ty cần dán API key'),('pricing_confirmed','Đơn giá đã xác nhận'),('available','Hiện trong catalog cho người dùng')):
        fields+=f'<label><input type="checkbox" name="{key}" value="1"{" checked" if item.get(key, key!="pricing_confirmed") else ""}> {label}</label>'
    return f'''<form method="post" action="{action}" class="stack">{csrf_input(csrf)}<input type="hidden" name="version" value="{item.get('version',0)}">
{fields}<label>Mục đích / lưu ý<textarea name="note" maxlength="1500">{h(item.get('note',''))}</textarea></label><button>Lưu catalog</button></form>'''


def admin_catalog_page(user,companies,items,csrf):
    rows=''.join(f'<details class="panel"><summary>{h(i["provider"])} · {h(i["name"])} · {"Hiện" if i["available"] else "Ẩn"}</summary>{editor(i,csrf)}</details>' for i in items)
    return layout('Catalog model',f'''<h1>Catalog model toàn hệ thống</h1><p>Chỉ chứa tên, endpoint, khả năng và giá tham khảo. Không chứa API key của admin hay khách hàng.</p>
<p>Sửa catalog áp dụng cho kết nối được thêm mới; giá/key/phân bổ của các công ty đang dùng được giữ nguyên. Ẩn model ngừng cung cấp lựa chọn mới.</p>
<details class="panel"><summary>＋ Thêm model vào catalog</summary>{editor(None,csrf)}</details>{rows}''',workspace_nav(user,companies,csrf))
