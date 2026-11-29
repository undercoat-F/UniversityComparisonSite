"""ObserveLogStore が、切れた DB 接続をつなぎ直して書き込みをやり直すことの確認。"""
import unittest
from unittest.mock import patch

import psycopg2

from observer import observe_log
from observer.observe_log import ObserveLogStore, ObserveRunLogRecord


class _FakeCursor:
    def __init__(self, conn):
        self.conn = conn

    def execute(self, sql, params=None):
        if self.conn.fail_next:
            self.conn.fail_next = False
            self.conn.closed = 2
            raise psycopg2.OperationalError("server closed the connection unexpectedly")
        self.conn.executed.append(sql)

    def fetchone(self):
        return (42,)

    def close(self):
        pass


class _FakeConn:
    def __init__(self, fail_next=False):
        self.closed = 0
        self.fail_next = fail_next
        self.executed = []
        self.commits = 0
        self.autocommit = True

    def cursor(self):
        if self.closed:
            raise psycopg2.InterfaceError("connection already closed")
        return _FakeCursor(self)

    def commit(self):
        self.commits += 1

    def rollback(self):
        pass

    def close(self):
        self.closed = 1


class TestObserveLogReconnect(unittest.TestCase):
    def test_reconnects_when_server_dropped_the_connection(self):
        # 1本目は実行中に切れ、2本目でやり直して成功する
        conns = [_FakeConn(fail_next=True), _FakeConn()]
        with patch.object(observe_log.psycopg2, "connect", side_effect=conns) as connect:
            store = ObserveLogStore(pg_dsn="postgresql://example", schema_path="unused.sql")
            run_id = store.create_run(ObserveRunLogRecord(external_run_id=None, source_count=1))

        self.assertEqual(run_id, 42)
        self.assertEqual(connect.call_count, 2)
        self.assertEqual(conns[1].commits, 1)

    def test_reconnects_when_connection_was_already_closed(self):
        first, second = _FakeConn(), _FakeConn()
        with patch.object(observe_log.psycopg2, "connect", side_effect=[first, second]):
            store = ObserveLogStore(pg_dsn="postgresql://example", schema_path="unused.sql")
            store.create_run(ObserveRunLogRecord(external_run_id=None, source_count=1))
            first.closed = 2  # アイドルの間に切れた
            store.finish_run(42, ObserveRunLogRecord(external_run_id=None, source_count=1))

        self.assertEqual(second.commits, 1)

    def test_gives_up_after_one_retry(self):
        conns = [_FakeConn(fail_next=True), _FakeConn(fail_next=True)]
        with patch.object(observe_log.psycopg2, "connect", side_effect=conns):
            store = ObserveLogStore(pg_dsn="postgresql://example", schema_path="unused.sql")
            with self.assertRaises(psycopg2.OperationalError):
                store.create_run(ObserveRunLogRecord(external_run_id=None, source_count=1))


if __name__ == "__main__":
    unittest.main()
