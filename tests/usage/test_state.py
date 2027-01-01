import unittest

from codex_monitor.usage.state import RuntimeState


class States(unittest.TestCase):
    def test_async_question(self):
        s = RuntimeState()
        s.apply(dict(kind='turn_started', time=0, turn_id='t'))
        s.apply(dict(kind='item_started', time=1, turn_id='t', id='a', phase='tool'))
        s.apply(
            dict(kind='request_created', time=2, turn_id='t', id='q', request_type='question', blocking=False)
        )
        self.assertEqual(s.status, '工具运行中')
        self.assertTrue(s.pending_question)
        self.assertEqual(s.since, 1)

    def test_wait_and_terminal(self):
        s = RuntimeState()
        s.apply(dict(kind='turn_started', time=0, turn_id='t'))
        s.apply(
            dict(kind='request_created', time=2, turn_id='t', id='q', request_type='approval', blocking=True)
        )
        self.assertEqual(s.status, '等待操作授权')
        s.apply(dict(kind='request_resolved', time=4, turn_id='t', id='q'))
        self.assertEqual(s.status, '正在处理')
        s.apply(dict(kind='turn_completed', time=5, turn_id='t', outcome='interrupted'))
        s.apply(dict(kind='item_started', time=3, turn_id='t', id='x', phase='output'))
        self.assertEqual(s.status, '已停止')

    def test_retry(self):
        s = RuntimeState()
        s.apply(dict(kind='turn_started', time=0, turn_id='t'))
        s.apply(dict(kind='network_error', time=1, turn_id='t', error='disconnected'))
        self.assertEqual(s.status, '网络中断或连接异常')
        s.apply(dict(kind='retry_started', time=2, turn_id='t', attempt=1))
        self.assertEqual(s.status, '正在重连')
        s.apply(dict(kind='connection_restored', time=3, turn_id='t'))
        self.assertEqual(s.status, '正在处理')
