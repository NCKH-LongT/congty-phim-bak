"""The context catalog must reflect files added or changed between requests."""

import tempfile
import unittest
from pathlib import Path

from scripts.docs_context import documents


class DocsContextTests(unittest.TestCase):
    def test_new_and_modified_documents_are_discovered_without_cached_index(self):
        with tempfile.TemporaryDirectory() as folder:
            docs = Path(folder)
            original = docs / 'ban_dau.md'
            original.write_text('# Hướng dẫn\nNội dung chung.', encoding='utf-8')
            self.assertEqual([row['path'] for row in documents(docs)], ['ban_dau.md'])

            nested = docs / 'phong_ban'
            nested.mkdir()
            new_doc = nested / 'workflow.md'
            new_doc.write_text('# Quy trình mới\nĐiều phối n8n.', encoding='utf-8')
            ranked = documents(docs, 'quy trinh n8n')
            self.assertEqual(ranked[0]['path'], 'phong_ban/workflow.md')
            self.assertEqual(len(ranked), 2)

            original.write_text('# Credit\nThanh toán và hóa đơn.', encoding='utf-8')
            changed = documents(docs, 'thanh toan')
            self.assertEqual(changed[0]['path'], 'ban_dau.md')
            self.assertEqual(changed[0]['title'], 'Credit')
            new_doc.unlink()
            self.assertEqual([row['path'] for row in documents(docs)], ['ban_dau.md'])


if __name__ == '__main__':
    unittest.main()
