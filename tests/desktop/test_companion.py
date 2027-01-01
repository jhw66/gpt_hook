import unittest

from codex_monitor.ui.companion import FACES, notices, robot


def chat(key, status='正在处理', end=None, **runtime):
    row = dict(id=key, root=key, thread=key, start=80, end=end, status=status)
    return dict(title='聊天 ' + key, turns=[row], runtime=dict(turn=key, **runtime))


class CompanionTests(unittest.TestCase):
    def test_attention_first_and_one_notice_per_chat(self):
        threads = {
            'a': chat('a'),
            'b': chat('b', '回答完毕', 98),
            'c': chat('c', '执行失败', 90),
            'd': chat('d', pending={'ask': ['question', False]}),
            'e': chat('e', pending={'ask': ['approval', True]}),
        }
        threads['a']['turns'].append(chat('older', '网络错误', 99)['turns'][0])
        result = notices(threads, 100)
        self.assertEqual([n.face for n in result], ['approval', 'question', 'failed', 'done', 'busy'])
        self.assertIn('仍在运行', result[1].detail)
        self.assertEqual([n.face for n in notices(threads, 140)], ['approval', 'question', 'busy'])

    def test_notifications_expire_without_new_events(self):
        for label, face, seconds in [
            ('网络错误', 'offline', 45),
            ('执行失败', 'failed', 45),
            ('回答完毕', 'done', 12),
            ('已停止', 'stopped', 8),
        ]:
            threads = {'a': chat('a', label, 100)}
            self.assertEqual(notices(threads, 100)[0].face, face)
            self.assertEqual(notices(threads, 100 + seconds), [])
        self.assertEqual(notices({'a': chat('a', '状态待确认'), 'w': dict(turns=[])}, 100), [])

    def test_child_keeps_parent_active_and_surfaces_its_question(self):
        parent = chat('a', '回答完毕', 90)
        child = chat('b', pending={'q': ['question', True]})
        sub = child['turns'][0]
        sub.update(root='a')
        row = parent['turns'][0]
        row.update(active_children=1, agent_turns=[sub])
        threads = {'a': parent, 'b': child}
        result = notices(threads, 120)
        self.assertEqual([(n.thread, n.face) for n in result], [('a', 'question')])
        child['runtime']['pending'].clear()
        self.assertEqual(notices(threads, 120)[0].face, 'busy')
        row.update(active_children=0, task_end=119)
        self.assertEqual(notices(threads, 120)[0].face, 'done')
        row.update(uncertain_children=1)
        self.assertEqual(notices(threads, 120), [])

    def test_runtime_must_belong_to_same_turn(self):
        a = chat('a')
        a['runtime'].update(status='正在重连', turn='old')
        self.assertEqual(notices({'a': a}, 100)[0].face, 'busy')
        a['runtime'].update(turn='a')
        self.assertEqual(notices({'a': a}, 100)[0].face, 'retry')
        a['runtime'].update(status='网络中断或连接异常')
        self.assertEqual(notices({'a': a}, 100)[0].face, 'offline')

    def test_every_face_has_a_distinct_silhouette_or_expression(self):
        images = {robot(key, 'white', 'black', 20).tobytes() for key in FACES}
        self.assertEqual(len(images), len(FACES))
