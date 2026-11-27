"""Validation shared by HTTP routes."""

from http import HTTPStatus


class InvalidRequest(Exception):
    def __init__(self, message, status=HTTPStatus.BAD_REQUEST):
        self.message = message
        self.status = status


def field(form, name, limit):
    value = form.get(name, "").strip()
    if not value or len(value) > limit or "\x00" in value:
        raise InvalidRequest(f"Vui lòng nhập nội dung hợp lệ, tối đa {limit} ký tự.")
    return value
