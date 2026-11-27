"""List current docs with lightweight, accent-insensitive relevance scores.

The index is computed on every invocation and is never written to disk.
"""

import argparse
import re
import sys
import unicodedata
from pathlib import Path


def normalize(text):
    text = unicodedata.normalize('NFKD', text.casefold()).replace('đ', 'd')
    return ''.join(char for char in text if not unicodedata.combining(char))


def documents(docs_dir, query=''):
    """Return current paths and titles, ranked using words in the query."""
    terms = {term for term in re.findall(r'[a-z0-9_]+', normalize(query)) if len(term) >= 3}
    result = []
    for path in docs_dir.rglob('*.md'):
        if not path.is_file():
            continue
        try:
            content = path.read_text(encoding='utf-8-sig')
        except (OSError, UnicodeError):
            result.append({'path': path.relative_to(docs_dir).as_posix(), 'title': '(không đọc được)', 'score': 0})
            continue
        title = next((line.lstrip().lstrip('#').strip() for line in content.splitlines()
                      if line.lstrip().startswith('#')), path.stem)
        name = normalize(path.as_posix() + ' ' + title)
        body = normalize(content)
        score = sum((10 if term in name else 0) + min(body.count(term), 5) for term in terms)
        result.append({'path': path.relative_to(docs_dir).as_posix(), 'title': title, 'score': score})
    return sorted(result, key=lambda item: (-item['score'], item['path'].casefold()))


def main():
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--query', default='', help='Từ khóa của yêu cầu hiện tại')
    parser.add_argument('--docs-dir', type=Path, default=Path(__file__).resolve().parents[1] / 'docs')
    args = parser.parse_args()
    if not args.docs_dir.is_dir():
        parser.error(f'Không tìm thấy thư mục tài liệu: {args.docs_dir}')
    items = documents(args.docs_dir, args.query)
    print(f'Tài liệu hiện có: {len(items)} (điểm là gợi ý từ khóa, cần đọc và đối chiếu source).')
    for item in items:
        print(f"[{item['score']}] docs/{item['path']} · {item['title']}")


if __name__ == '__main__':
    main()
