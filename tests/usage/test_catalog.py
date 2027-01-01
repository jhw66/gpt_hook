import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from codex_monitor.usage.engine import Engine


class CatalogTests(unittest.TestCase):
    def test_new_chat_then_rename_without_rollout(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'data').mkdir()
            engine = Engine(root)
            engine.open_db()
            source = sqlite3.connect(root / 'state_5.sqlite')
            try:
                source.execute('create table threads(id,name,title,created_at_ms,thread_source)')
                source.execute("insert into threads values('chat',NULL,'首条提问',5000,'user')")
                source.commit()
                engine.titles(root)
                engine.publish()
                self.assertEqual(engine.get()['chat']['last'], 5)
                self.assertEqual(engine.get()['chat']['turns'], [])
                (root / 'session_index.jsonl').write_text(
                    json.dumps(dict(id='chat', thread_name='索引标题')), encoding='utf-8'
                )
                engine.titles(root)
                engine.publish()
                self.assertEqual(engine.get()['chat']['title'], '索引标题')
                source.execute("update threads set name='我的新标题'")
                source.commit()
                engine.titles(root)
                engine.publish()
                self.assertEqual(engine.get()['chat']['title'], '我的新标题')
            finally:
                source.close()
                engine.db.close()

    def test_work_catalog_without_codex_rollout(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'data').mkdir()
            (root / 'sqlite').mkdir()
            engine = Engine(root)
            engine.open_db()
            desk = sqlite3.connect(root / 'sqlite/codex.db')
            try:
                desk.execute(
                    'create table local_thread_catalog(thread_id,display_title,source_kind,source_updated_at,missing_candidate)'
                )
                desk.execute("insert into local_thread_catalog values('sql','示例对话','chatgpt',100,0)")
                desk.execute("insert into local_thread_catalog values('gone','gone','chatgpt',120,1)")
                desk.commit()
                engine.titles(root)
                engine.publish()
                self.assertEqual(set(engine.get()), {'sql'})
                chat = engine.get()['sql']
                self.assertEqual((chat['title'], chat['last'], chat['turns']), ('示例对话', 100, []))
                desk.execute('create table active_chat_turns(thread_id,observed_at_ms)')
                desk.execute("insert into active_chat_turns values('sql',135000)")
                desk.commit()
                engine.titles(root)
                engine.publish()
                self.assertEqual(engine.get()['sql']['last'], 135)
                self.assertEqual(engine.get()['sql']['catalog_status'], '桌面有活动标记')
            finally:
                engine.db.close()
                desk.close()
