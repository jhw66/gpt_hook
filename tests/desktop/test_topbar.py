import unittest
from unittest.mock import patch

from codex_monitor.ui.topbar import activity_rows, open_thread, summary


def thread(key, status='正在处理', end=None, **runtime):
    turn = dict(thread=key, id=key, root=key, start=20, progress=70, end=end, status=status)
    return dict(title='聊天 ' + key, turns=[turn], runtime=dict(turn=key, **runtime))


class TopBarTests(unittest.TestCase):
    def test_only_launch_canonical_chat_uris(self):
        key = '11111111-1111-4111-8111-111111111111'
        with patch('os.startfile', create=True) as launch:
            self.assertFalse(open_thread(key + '/other'))
            self.assertFalse(open_thread(''))
            self.assertTrue(open_thread(key))
            launch.assert_called_once_with('codex://threads/' + key)
            launch.side_effect = OSError
            self.assertFalse(open_thread(key))

    def test_counts_pending_and_recent_results_separately(self):
        threads = {
            'a': thread('a'),
            'b': thread('b'),
            'c': thread('c', pending={'q': ['question', True]}),
            'd': thread('d', '回答完毕', 96),
            'e': thread('e', '已停止', 90),
            'f': thread('f', '状态待确认'),
            'g': dict(turns=[]),
        }
        rows = activity_rows(threads, 100)
        self.assertEqual(summary(rows), ('question', '待回答 1', '运行 2'))
        self.assertEqual([r.notice.face for r in rows], ['question', 'done', 'busy', 'busy'])
        self.assertEqual([r.notice.thread for r in rows if r.finished], ['d'])
        threads['c']['runtime']['pending']['q'][1] = False
        self.assertEqual(summary(activity_rows(threads, 100)), ('question', '待回答 1', '运行 3'))
        threads['c']['runtime']['pending'].clear()
        self.assertEqual(summary(activity_rows(threads, 110)), ('busy', '运行中', '3'))

    def test_status_lifetime_and_progress(self):
        for face, status in [
            ('done', '回答完毕'),
            ('failed', '执行失败'),
            ('offline', '网络错误'),
            ('stopped', '已停止'),
        ]:
            chats = {'a': thread('a', status, 98)}
            (row,) = activity_rows(chats, 100)
            self.assertTrue(row.finished)
            self.assertEqual(row.elapsed, '1:18')
            self.assertEqual(summary([row])[0], face)
            self.assertEqual(summary(activity_rows(chats, 150)), ('idle', '空闲', ''))
        a = thread('a', tool_names={'t': 'exec_command'})
        a['turns'][0]['tools'] = [dict(end=55), dict(end=None)]
        (row,) = activity_rows({'a': a}, 100)
        self.assertEqual(row.elapsed, '1:20')
        self.assertEqual(row.progress, '执行命令  ·  已完成 1 次工具调用  ·  30 秒前更新')
        a['runtime'].update(status='正在重连', retry_count=2)
        (row,) = activity_rows({'a': a}, 101)
        self.assertIn('第 2 次重连', row.progress)
        self.assertFalse(row.working)
        self.assertFalse(row.finished)
        a['runtime'].update(pending={'a': ['approval', True]})
        self.assertEqual(summary(activity_rows({'a': a}, 102)), ('approval', '待授权 1', ''))

    def test_older_live_children_do_not_disappear_or_double_count(self):
        main = thread('a')
        child = thread('b')
        child['turns'][0]['root'] = 'old'
        main['turns'].append(
            dict(
                thread='a',
                id='old',
                root='old',
                start=5,
                end=40,
                active_children=1,
                agent_turns=child['turns'],
            )
        )
        rows = activity_rows({'a': main, 'b': child}, 100)
        self.assertEqual(summary(rows), ('busy', '运行中', '2'))
        self.assertEqual({r.notice.thread for r in rows}, {'a'})
        self.assertEqual(rows[1].elapsed, '1:35')
        self.assertIn('1 个子任务运行中', rows[1].progress)
