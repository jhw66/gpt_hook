import json
import tempfile
import unittest
from pathlib import Path

import zstandard

from codex_monitor.usage.engine import Engine


class ImportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / 'data').mkdir()
        self.engine = Engine(self.root)
        self.engine.open_db()

    def tearDown(self):
        self.engine.db.close()
        self.tmp.cleanup()

    def records(self):
        return [
            {'type': 'session_meta', 'payload': {'id': 'parent'}},
            {
                'type': 'event_msg',
                'timestamp': '2026-11-20T00:00:00Z',
                'ordinal': 1,
                'payload': {'type': 'task_started', 'turn_id': 't', 'root_turn_id': 't'},
            },
            {
                'type': 'token_usage_record',
                'ordinal': 2,
                'payload': {
                    'response_id': 'r',
                    'thread_id': 'parent',
                    'turn_id': 't',
                    'root_turn_id': 't',
                    'usage': {
                        'input_tokens': 100,
                        'cached_input_tokens': 50,
                        'output_tokens': 20,
                        'reasoning_output_tokens': 10,
                    },
                },
            },
            {
                'type': 'event_msg',
                'ordinal': 3,
                'payload': {
                    'type': 'task_complete',
                    'turn_id': 't',
                    'duration_ms': 19000,
                    'time_to_first_token_ms': 2000,
                },
            },
        ]

    def write(self, name, records):
        p = self.root / name
        raw = ''.join(json.dumps(r) + '\n' for r in records).encode()
        p.write_bytes(zstandard.ZstdCompressor().compress(raw) if name.endswith('.zst') else raw)
        return p

    def total(self):
        return self.engine.db.execute('select count(*) from calls').fetchone()[0]

    def test_archive_reimport(self):
        records = self.records()
        path = self.write('source.jsonl', records)
        self.engine.ingest(path)
        self.engine.ingest(path)
        self.engine.ingest(self.write('archive.jsonl.zst', records))
        self.assertEqual(self.total(), 1)

    def test_inherited_response(self):
        records = self.records()
        self.engine.ingest(self.write('parent.jsonl', records))
        records[0]['payload'] = {
            'id': 'child',
            'parent_thread_id': 'parent',
            'subagent_history_start_ordinal': 4,
        }
        self.engine.ingest(self.write('child.jsonl', records))
        self.assertEqual(self.total(), 1)
        self.assertEqual(
            self.engine.db.execute('select count(*) from turns where thread=?', ('child',)).fetchone()[0], 0
        )

    def test_partial_append(self):
        p = self.write('active.jsonl', self.records()[:2])
        self.engine.ingest(p)
        raw = json.dumps(self.records()[2]).encode()
        with p.open('ab') as f:
            f.write(raw[:20])
        self.engine.ingest(p)
        self.assertEqual(self.total(), 0)
        with p.open('ab') as f:
            f.write(raw[20:] + b'\n')
        self.engine.ingest(p)
        self.assertEqual(self.total(), 1)
