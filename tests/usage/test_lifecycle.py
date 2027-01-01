import json
import sqlite3
import unittest

from . import test_import


class LifecycleTests(unittest.TestCase):
    setUp = test_import.ImportTests.setUp
    tearDown = test_import.ImportTests.tearDown
    records = test_import.ImportTests.records
    write = test_import.ImportTests.write
    total = test_import.ImportTests.total

    def record(self, event, at, **payload):
        return dict(type='event_msg', timestamp=at, payload=dict(type=event, **payload))

    def test_runtime_alerts_and_recovery(self):
        self.engine.started = 99
        rows = [
            dict(type='session_meta', payload=dict(id='parent')),
            self.record('task_started', 100, turn_id='t'),
        ]

        def append(event, at, **payload):
            rows.append(self.record(event, at, **payload))
            self.engine.ingest(self.write('events.jsonl', rows))
            self.engine.publish()
            chat = self.engine.get()['parent']
            self.assertEqual(chat['turns'][0]['progress'], at)
            return chat['runtime']['status']

        self.assertEqual(append('network_error', 101), '网络中断或连接异常')
        self.assertEqual(append('retry_started', 102, attempt=2), '正在重连')
        self.assertEqual(append('connection_restored', 103), '正在处理')
        self.assertEqual(append('exec_approval_request', 104, call_id='a'), '等待操作授权')
        self.assertEqual(append('exec_command_begin', 105, call_id='a'), '正在处理')
        self.assertEqual(append('error', 106, message='server overloaded'), '执行失败')
        rows.append(dict(type='response_item', timestamp=107, payload=dict(type='reasoning')))
        self.assertEqual(append('item_completed', 108, item=dict(id='r', type='Reasoning')), '正在处理')
        error = dict(codex_error_info={'response_stream_disconnected': {}}, message='connection lost')
        self.assertEqual(append('task_complete', 109, error=error), '网络错误')
        self.assertEqual(self.engine.get()['parent']['turns'][0]['status'], '网络错误')
        append('task_started', 110, turn_id='t2')
        self.assertEqual(append('task_complete', 111, error={'message': 'usage limit'}), '执行失败')

    def test_async_question_resolves_only_on_matching_reply(self):
        rows = [
            dict(type='session_meta', payload=dict(id='parent')),
            self.record('task_started', 100, turn_id='t'),
        ]

        def add(kind, **data):
            rows.append(
                dict(type='response_item', timestamp=100 + len(rows), payload=dict(type=kind, **data))
            )
            self.engine.ingest(self.write('questions.jsonl', rows))
            self.engine.publish()
            return self.engine.get()['parent']['runtime']['pending']

        for key in ('q', 'qq'):
            add('function_call', name='request_user_input_async', call_id=key)
            self.assertIn(key, add('function_call_output', call_id=key, output='{"accepted":true}'))
        self.assertEqual(len(add('message', role='user', content=[{'text': 'q'}])), 2)
        reply = json.dumps([dict(questionItemId=json.dumps(['request_user_input_async', 'qq']))])
        text = '<send_user_message_question_reply>\n' + reply + '\n</send_user_message_question_reply>'
        self.assertEqual(list(add('message', role='user', content=[{'text': text}])), ['q'])

    def test_startup_requires_recent_progress_and_live_index(self):
        self.engine.started = 500
        with sqlite3.connect(self.root / 'thread_history_1.sqlite') as db:
            db.execute('CREATE TABLE thread_turns(thread_id,turn_id,status,completed_at)')
            db.executemany(
                "INSERT INTO thread_turns VALUES(?,?,'inProgress',NULL)", [('old', 't'), ('recent', 't')]
            )
        db.close()
        self.engine.load_recent_runs(self.root)
        for key, at in [('old', 100), ('recent', 480), ('unconfirmed', 490)]:
            rows = [
                dict(type='session_meta', payload=dict(id=key)),
                self.record('task_started', at, turn_id='t'),
            ]
            self.engine.ingest(self.write(key + '.jsonl', rows))
        self.engine.publish()
        statuses = {key: chat['turns'][0]['status'] for key, chat in self.engine.get().items()}
        self.assertEqual(statuses, {'old': '状态待确认', 'recent': '正在处理', 'unconfirmed': '状态待确认'})

    def test_cross_turn_child_stays_original(self):
        rows = [
            dict(type='session_meta', payload=dict(id='parent')),
            self.record('task_started', 100, turn_id='first', root_turn_id='first'),
            self.record('task_complete', 110, turn_id='first'),
            self.record('task_started', 115, turn_id='second', root_turn_id='second'),
            self.record('task_complete', 130, turn_id='second'),
        ]
        self.engine.ingest(self.write('parent.jsonl', rows))
        child = [
            dict(type='session_meta', payload=dict(id='child', parent_thread_id='parent')),
            self.record('task_started', 105, turn_id='childturn', root_turn_id='first'),
            dict(
                type='token_usage_record',
                timestamp=120,
                payload=dict(
                    response_id='r',
                    thread_id='child',
                    turn_id='childturn',
                    root_turn_id='first',
                    usage=dict(input_tokens=100, output_tokens=50),
                ),
            ),
            self.record('task_complete', 125, turn_id='childturn'),
        ]
        self.engine.ingest(self.write('child.jsonl', child))
        self.engine.publish()
        _, key, totals, report = self.engine.prepared
        self.assertEqual(key, self.engine.report_key)
        self.assertIs(report.threads, self.engine.get())
        self.assertEqual(totals, {'parent': 150})
        self.assertEqual(report.groups['parent', None].total, 150)
        turns = {t['id']: t for t in self.engine.get()['parent']['turns']}
        self.assertEqual(turns['first']['output'], 50)
        self.assertIsNone(turns['second']['output'])
        self.assertEqual(turns['first']['elapsed'], 25)
        self.engine.publish()
        self.assertIsNot(report.threads, self.engine.get())
        self.assertEqual(report.threads['parent']['turns'], self.engine.get()['parent']['turns'])
        self.assertEqual(report.totals.total, 150)

    def test_out_of_order_completion(self):
        rows = [
            dict(type='session_meta', payload=dict(id='parent')),
            self.record('task_complete', 119, turn_id='t', started_at=100, duration_ms=19000),
            self.record('task_started', 100, turn_id='t', root_turn_id='t'),
        ]
        self.engine.ingest(self.write('order.jsonl', rows))
        row = self.engine.db.execute('select * from turns').fetchone()
        self.assertEqual(row['status'], '回答完毕')
        self.assertEqual(row['end'], 119)

    def test_resume_clears_old_end(self):
        rows = [
            dict(type='session_meta', payload=dict(id='parent')),
            self.record('task_started', 100, turn_id='t', root_turn_id='t'),
            self.record('turn_aborted', 110, turn_id='t'),
            self.record('task_started', 120, turn_id='t', root_turn_id='t'),
        ]
        self.engine.ingest(self.write('resume.jsonl', rows))
        row = self.engine.db.execute('select * from turns').fetchone()
        self.assertIsNone(row['end'])
        self.assertEqual(row['status'], '正在处理')

    def test_missing_token_fields_stay_missing(self):
        records = self.records()
        records[2]['payload']['usage'].pop('cached_input_tokens')
        self.engine.ingest(self.write('missing.jsonl', records))
        self.engine.publish()
        self.assertIsNone(self.engine.get()['parent']['turns'][0]['cached'])

    def test_legacy_first_original_response(self):
        usage = dict(input_tokens=100, output_tokens=10, total_tokens=110)
        rows = [
            dict(type='session_meta', payload=dict(id='parent')),
            self.record('task_started', 100, turn_id='t', root_turn_id='t'),
            self.record('token_count', 105, info=dict(total_token_usage=usage, last_token_usage=usage)),
        ]
        self.engine.ingest(self.write('old.jsonl', rows))
        self.assertEqual(self.total(), 1)

    def test_real_metric_pipeline(self):
        rows = [
            dict(type='session_meta', payload=dict(id='parent')),
            self.record('task_started', 100, turn_id='t', root_turn_id='t'),
        ]
        for ident, kind, start, end, tokens in [
            ('r1', 'Reasoning', 102, 104, None),
            ('tool', 'CommandExecution', 104, 114, None),
            ('r2', 'Reasoning', 114, 116, None),
            ('body', 'AgentMessage', 116, 119, 120),
        ]:
            rows.append(
                self.record(
                    'item_completed',
                    end,
                    turn_id='t',
                    thread_id='parent',
                    item=dict(id=ident, type=kind, phase='final_answer'),
                    started_at_ms=start * 1000,
                    completed_at_ms=end * 1000,
                    content_token_count=tokens,
                )
            )
        rows += [
            dict(
                type='token_usage_record',
                timestamp=119,
                payload=dict(
                    response_id='r',
                    thread_id='parent',
                    turn_id='t',
                    root_turn_id='t',
                    usage=dict(input_tokens=100, output_tokens=200, reasoning_output_tokens=80),
                ),
            ),
            self.record('task_complete', 119, turn_id='t', duration_ms=19000),
        ]
        self.engine.ingest(self.write('metrics.jsonl', rows))
        self.engine.publish()
        turn = self.engine.get()['parent']['turns'][0]
        self.assertEqual(turn['elapsed'], 19)
        self.assertEqual(turn['tool_time'], 10)
        self.assertEqual(turn['unknown'], 2)
        self.assertEqual(turn['body_speed'], 40)
        self.assertAlmostEqual(turn['throughput'], 200 / 19)

    def test_archived_copy_does_not_replace_new_runtime(self):
        rows = [
            dict(type='session_meta', payload=dict(id='parent')),
            self.record('task_started', 100, turn_id='old', root_turn_id='old'),
            self.record('task_complete', 110, turn_id='old'),
        ]
        self.engine.ingest(self.write('old.jsonl', rows))
        newer = rows + [self.record('task_started', 120, turn_id='new', root_turn_id='new')]
        self.engine.ingest(self.write('new.jsonl', newer))
        self.engine.ingest(self.write('archive.jsonl.zst', rows))
        import json

        runtime = json.loads(
            self.engine.db.execute('select state from parser where thread=?', ('parent',)).fetchone()[0]
        )['_runtime']
        self.assertEqual(runtime['turn'], 'new')
        self.assertFalse(runtime['terminal'])

    def test_live_tool_from_paired_call_events(self):
        rows = [
            dict(type='session_meta', payload=dict(id='parent')),
            self.record('task_started', 100, turn_id='t', root_turn_id='t'),
            dict(
                type='response_item',
                timestamp=101,
                payload=dict(type='function_call', call_id='c', name='exec'),
            ),
        ]
        path = self.write('tools.jsonl', rows)
        self.engine.ingest(path)
        import json

        def state():
            return json.loads(
                self.engine.db.execute('select state from parser where thread=?', ('parent',)).fetchone()[0]
            )['_runtime']

        self.assertEqual(state()['status'], '工具运行中')
        rows.append(
            dict(type='response_item', timestamp=102, payload=dict(type='function_call_output', call_id='c'))
        )
        self.engine.ingest(self.write('tools.jsonl', rows))
        self.assertEqual(state()['status'], '正在处理')
