"""Application output budgets; provider/account quotas remain external."""

DEFAULT_OUTPUT_TOKENS = 4096
DEFAULT_AUTO_OUTPUT_TOKENS = 32768
MAX_OUTPUT_TOKENS = 65536
MAX_RESPONSE_CHARS = 1_000_000
TRUNCATED_REASONS = ('length', 'max_tokens', 'max_output_tokens')


class OutputTokenLimitError(ValueError):
    pass


def validate_output_limits(normal, ceiling):
    values = []
    for value in (normal, ceiling):
        if isinstance(value, bool) or not str(value).isascii() or not str(value).isdigit():
            raise ValueError('Hạn mức token phải là số nguyên.')
        number = int(value)
        if not 1024 <= number <= MAX_OUTPUT_TOKENS or number % 1024:
            raise ValueError('Token phải là bội số 1.024, từ 1.024 đến 65.536.')
        values.append(number)
    if values[1] < values[0]:
        raise ValueError('Trần quản lý không được thấp hơn hạn mức mặc định.')
    return tuple(values)
