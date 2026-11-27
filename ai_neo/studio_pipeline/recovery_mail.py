"""Deterministic supervisor reports; no model call or invented billing receipt."""

import json


RECOVERY_LABELS = {
    'scheduled': 'Đã lên lịch thử lại', 'retrying': 'Đã đưa lại vào hàng đợi',
    'recovered': 'Đã nhận phản hồi model', 'stopped': 'Cần kiểm tra kết nối mạng',
    'needs_review': 'Cần bằng chứng từ nhà cung cấp', 'cancelled': 'Đã hủy lịch thử lại',
    'closed': 'Đã xử lý lượt gọi', 'output_error': 'Phản hồi cần xử lý',
    'token_approved': 'Quản lý đã cấp thêm token', 'token_limit': 'Cần model có đầu ra lớn hơn',
    'token_blocked': 'Đã cấp token · đang chờ hạn mức', 'token_recovered': 'Đã nhận phản hồi với hạn mức mới',
    'token_model_changed': 'Tiếp tục với cấu hình model mới',
}


class StudioRecoveryMailMixin:
    @staticmethod
    def _studio_manager(connection, company_id):
        manager = connection.execute('''SELECT a.id FROM agents a JOIN roles r ON r.id=a.role_id
            WHERE a.company_id=? AND a.status='active' AND (r.title LIKE '%Phó giám đốc%' OR a.studio_key='An')
            ORDER BY CASE WHEN a.studio_key='studio_director' AND a.system_key='' THEN 0
                WHEN a.system_key='liem_deputy' THEN 1
                WHEN r.title LIKE '%Phó giám đốc%' THEN 2 ELSE 3 END,a.rowid LIMIT 1''', (company_id,)).fetchone()
        return manager[0] if manager else None

    def _recovery_report(self, connection, request_id, state):
        request = connection.execute('''SELECT q.*,j.company_id,j.title,j.error_text AS job_error FROM studio_requests q
            JOIN workflow_jobs j ON j.id=q.job_id WHERE q.id=?''', (request_id,)).fetchone()
        if not request:
            return
        label = RECOVERY_LABELS[state]
        grant = connection.execute('SELECT * FROM studio_token_grants WHERE request_id=?', (request_id,)).fetchone()
        granted_tokens = grant['to_tokens'] if grant else None
        if state == 'token_recovered':
            granted_tokens = connection.execute('''SELECT output_tokens FROM studio_requests WHERE job_id=? AND revision=?
                ORDER BY attempt DESC LIMIT 1''', (request['job_id'], request['revision'])).fetchone()[0]
        increase = f"{request['output_tokens']:,} → {granted_tokens:,}" if granted_tokens else f"{request['output_tokens']:,}"
        explanations = {
            'scheduled': 'Lỗi DNS xảy ra trước khi gửi yêu cầu. Đã trả lại ngân sách giữ chỗ, không trừ lượt gọi model. '
                         'Hệ thống sẽ thử lại theo lịch; bạn không cần nhập biên nhận hay chi phí.',
            'retrying': 'Đã đưa công việc lại vào hàng đợi. Worker vẫn kiểm tra hạn mức, ngân sách và đầu vào trước khi gọi model.',
            'recovered': 'Kết nối đã hoạt động và phản hồi model đã được lưu. Mở công việc để xem kết quả kiểm tra và duyệt theo quy trình.',
            'stopped': 'DNS vẫn lỗi sau 3 lần tự thử lại. Đã dừng để tránh lặp vô hạn. '
                       'Nhờ quản trị kiểm tra DNS/kết nối Docker; sau khi sửa, bấm Chạy lại ở công việc. Không cần biên nhận cho lỗi DNS này.',
            'needs_review': 'Tôi đã kiểm tra dữ liệu lưu trong hệ thống nhưng chưa đủ bằng chứng xác định kết quả hoặc chi phí. '
                            'Đang giữ ngân sách và dừng gọi lại để tránh tính phí trùng. Cần tra lịch sử nhà cung cấp; '
                            'không điền 0 hoặc tự đặt mã biên nhận khi chưa xác minh.',
            'cancelled': 'Công việc hoặc phiên bản đã thay đổi; lịch tự thử lại cũ đã được hủy.',
            'closed': 'Lượt gọi đã được xử lý. Xem công việc để theo dõi bước tiếp theo.',
            'output_error': 'Kết nối đã phục hồi và phản hồi mới đã lưu, nhưng đầu ra chưa hợp lệ nên chưa bàn giao. '
                            'Lượt gọi mới có thể tính phí; không tự gọi thêm. Mở công việc → Phản hồi model để xem nội dung. '
                            'Nguyên nhân: ' + request['job_error'],
            'token_approved': f'Quản lý đã duyệt tăng giới hạn đầu ra {increase} token cho bước này vì phản hồi bị cắt. '
                              'Công việc tự tiếp tục qua hàng đợi, có kiểm tra ngân sách và số lượt thử. '
                              'Đề nghị bạn cân nhắc model có đầu ra lớn hơn tại Model & nhân sự → Phòng ban. '
                              'Lượt bị cắt đã được tính usage; lượt mới có thể phát sinh thêm phí.',
            'token_limit': 'Đã tới trần token hoặc dùng đủ 3 lần tự nâng cho phiên bản này. '
                           'Bạn có thể đổi model phòng ban, điều chỉnh hạn mức model hoặc chia nhỏ công việc. '
                           'Quản lý không thể tự tăng giới hạn thật của nhà cung cấp API.',
            'token_blocked': f'Đã duyệt mức {increase} token, nhưng lượt mới chưa được gọi. '
                             'Nguyên nhân: ' + request['job_error'],
            'token_recovered': f'Đã nhận và lưu phản hồi sau khi cấp mức {increase} token. '
                               'Mở công việc để xem kết quả kiểm tra và duyệt theo quy trình. '
                               'Bạn vẫn có thể đổi model phù hợp hơn cho phòng ban.',
            'token_model_changed': 'Cấu hình model phòng ban đã được thay đổi. Công việc tiếp tục bằng cấu hình mới qua các bước kiểm tra ngân sách thông thường.',
        }
        body = 'Báo cáo giám sát tự động: ' + explanations[state]
        report = dict(type='request_recovery', state=state, label=label, model=request['model_name'],
                      attempt=request['attempt'], retry_at=request['retry_at'] if state == 'scheduled' else '',
                      released_usd=request['reserved_usd'] if request['status'] == 'not_sent' else None,
                      request_id=request_id)
        if state.startswith('token_'):
            report.update(output_tokens=request['output_tokens'], granted_tokens=granted_tokens,
                          model_id=request['model_id'], actual_usd=request['actual_usd'])
        mail_id = request['recovery_mail_id']
        if not mail_id:
            previous = connection.execute('''SELECT recovery_mail_id FROM studio_requests WHERE job_id=? AND revision=?
                AND attempt<? AND (status='not_sent' OR finish_reason IN ('length','max_tokens','max_output_tokens'))
                AND recovery_mail_id<>'' ORDER BY attempt DESC LIMIT 1''',
                (request['job_id'], request['revision'], request['attempt'])).fetchone()
            mail_id = previous[0] if previous else ''
        subject = f"{label}: {request['title']}"[:160]
        if mail_id:
            connection.execute('UPDATE office_mail SET subject=?,body=?,report_json=?,is_read=0 WHERE id=? AND company_id=?',
                               (subject, body, json.dumps(report, ensure_ascii=False), mail_id, request['company_id']))
        else:
            # Film companies use An (the producer); existing deputy directors take priority.
            manager = self._studio_manager(connection, request['company_id'])
            mail_id = self._mail(connection, request['company_id'], manager, 'request_recovery',
                                 subject, body, report=report, job_id=request['job_id'])
        connection.execute('UPDATE studio_requests SET recovery_state=?,recovery_mail_id=? WHERE id=?',
                           (state, mail_id, request_id))
