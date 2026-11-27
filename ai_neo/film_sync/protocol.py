"""Only call tools whose names and input fields were advertised by this server."""

from ai_neo import film_mcp


class FilmWait(Exception):
    def __init__(self, message, status='waiting_capability'):
        super().__init__(message)
        self.status = status


def tool_data(result):
    return film_mcp.result_data(result)


def accepts_fields(tool, fields):
    schema = tool.get('inputSchema', {}) if tool else {}
    return (bool(tool) and set(fields) <= set(schema.get('properties', {}))
            and set(schema.get('required', [])) <= set(fields))


class FilmClient:
    def __init__(self, store, op):
        self.store, self.op, self.write_started = store, op, False
        if not store.film_connection(op['owner_id'], op['company_id']):
            raise FilmWait('Kết nối tài khoản Film Studio tại Model & nhân sự để quản lý tạo dự án.', 'waiting_connection')
        self.tools = {t['name']: t for t in film_mcp.list_tools(store, op['owner_id'], op['company_id'])}

    def require(self, name, fields):
        tool = self.tools.get(name)
        if not accepts_fields(tool, fields):
            raise FilmWait(f'Film Studio chưa cung cấp {name} với schema cần thiết. Yêu cầu bổ sung đã ghi trong update.md; quản lý chưa gửi thao tác này.')

    def call(self, name, arguments, *, write=False):
        from ai_neo.billing.generation import BillingPreflightError
        self.require(name, arguments)
        self.store.renew_film_claim(self.op)
        previous_write=self.write_started
        if write:
            self.write_started = True
        try:
            return tool_data(film_mcp.call_tool(self.store, self.op['owner_id'], self.op['company_id'], name, arguments))
        except BillingPreflightError as error:
            self.write_started=previous_write
            with self.store.connect() as c:
                c.execute("""UPDATE studio_film_operations SET request_sent=0,reserved_usd=NULL WHERE id=?
                    AND claim_token=? AND remote_job_id='' AND progress_json='{}'""",(self.op['id'],self.op['claim_token']))
            raise FilmWait(str(error),'waiting_capability') from error


def object_result(result):
    if not isinstance(result, dict):
        raise ValueError('Film Studio trả cấu trúc kết quả chưa hợp lệ.')
    return result


def project_result(result, project_id):
    result = object_result(result)
    if result.get('projectId') != project_id:
        raise ValueError('Kết quả Film Studio không thuộc dự án đã gắn với kế hoạch.')
    return result
