"""Initialization refactor regressions without importing/starting the Flask app.

Run: python3 -m unittest discover -s OntiCards_Api/test -p test_init_sql.py -v
Only the two named functions are loaded; no model, credentials or service imports.
"""
import ast
from contextlib import nullcontext
import logging
import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock


APP_SOURCE = Path(__file__).resolve().parents[1] / "app.py"


def load_functions(source=APP_SOURCE):
    tree = ast.parse(source.read_text(encoding="utf-8"))
    functions = [node for node in tree.body
                 if isinstance(node, ast.FunctionDef)
                 and node.name in {"_split_sql_statements", "execute_init_sql"}]
    namespace = {"os": os, "__file__": str(source), "text": lambda value: value}
    exec(compile(ast.Module(body=functions, type_ignores=[]), str(source), "exec"),
         namespace)
    return namespace


class InitSqlTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.functions = load_functions()

    def split(self, sql):
        return self.functions["_split_sql_statements"](sql)

    def test_empty_and_full_line_comments(self):
        for sql in ("", " \n\t", "# ignored\n-- comment\n", "-- comment;\n"):
            with self.subTest(sql=sql):
                self.assertEqual(self.split(sql), [])

    def test_hash_comments_removed_but_inline_hash_retained(self):
        sql = "# ignored\n  # also ignored\nSELECT 'has#tag';"
        self.assertEqual(self.split(sql), ["SELECT 'has#tag';"])

    def test_multiple_statements_on_one_line_keep_all_content(self):
        sql = "CREATE TABLE demo(id int); INSERT INTO demo VALUES (1);"
        self.assertEqual(self.split(sql), [sql])

    def test_multiline_literal_keeps_comment_looking_line(self):
        sql = "INSERT INTO demo(body) VALUES ('first\n-- keep this line\nlast');"
        self.assertEqual(self.split(sql), [sql])

    def test_quoted_semicolons_and_multiline_statement(self):
        sql = "SELECT 'a;b', \"semi;colon\"\nFROM demo;\nSELECT 2;"
        self.assertEqual(self.split(sql),
                         ["SELECT 'a;b', \"semi;colon\"\nFROM demo;", "SELECT 2;"])

    def test_escaped_quote_does_not_end_literal(self):
        sql = r"SELECT 'can\'t;stop';" + "\nSELECT 2;"
        self.assertEqual(self.split(sql), [r"SELECT 'can\'t;stop';", "SELECT 2;"])

    def test_trailing_unterminated_statement_retained(self):
        self.assertEqual(self.split("SELECT 1;\nSELECT 2"), ["SELECT 1;", "SELECT 2"])

    def test_attached_dash_comment_retained(self):
        self.assertEqual(self.split("-- explanation\nSELECT 1;"),
                         ["-- explanation\nSELECT 1;"])

    def run_init(self, sql, execute=None, missing=False):
        namespace = load_functions()
        logger = Mock(spec=logging.Logger)
        calls = []
        connection = SimpleNamespace(execute=execute or calls.append)
        namespace["db"] = SimpleNamespace(
            engine=SimpleNamespace(begin=lambda: nullcontext(connection)))
        app = SimpleNamespace(logger=logger, app_context=nullcontext)
        with TemporaryDirectory() as directory:
            namespace["__file__"] = str(Path(directory) / "app.py")
            if not missing:
                (Path(directory) / "init.sql").write_text(sql, encoding="utf-8")
            result = namespace["execute_init_sql"](app)
        return result, calls, logger

    def test_missing_and_empty_scripts_return_false(self):
        result, calls, logger = self.run_init("", missing=True)
        self.assertFalse(result)
        self.assertEqual(calls, [])
        logger.warning.assert_called_once()
        result, calls, logger = self.run_init("-- only comment\n# skipped")
        self.assertFalse(result)
        self.assertEqual(calls, [])
        logger.warning.assert_called_once()

    def test_execution_preserves_seed_rows_and_multiline_text(self):
        # Portable synthetic SQL proves the retained content reaches execution.
        # This is SQLite only, not a PostgreSQL initialization test.
        sql = ("CREATE TABLE demo(body text); INSERT INTO demo VALUES ('seed');\n"
               "INSERT INTO demo VALUES ('first\n-- keep this line\nlast');")
        with sqlite3.connect(":memory:") as connection:
            result, _, _ = self.run_init(sql, execute=connection.executescript)
            rows = connection.execute("SELECT body FROM demo").fetchall()
        self.assertTrue(result)
        self.assertEqual(rows, [("seed",), ("first\n-- keep this line\nlast",)])

    def test_execution_failure_keeps_diagnostic_and_next_statement(self):
        calls = []

        def execute(statement):
            calls.append(statement)
            if statement == "SELECT 1;":
                raise RuntimeError("synthetic failure")

        result, _, logger = self.run_init("SELECT 1;\nSELECT 2;", execute=execute)
        self.assertTrue(result)  # Preserve the existing per-statement policy.
        self.assertEqual(calls, ["SELECT 1;", "SELECT 2;"])
        self.assertTrue(any("问题语句预览: SELECT 1;" in call.args[0]
                            for call in logger.error.call_args_list))


if __name__ == "__main__":
    unittest.main()
