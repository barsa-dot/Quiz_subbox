import sqlite3
from contextlib import suppress

import libsql


class Row(dict):
    def __getitem__(self, key):
        if isinstance(key, int):
            return tuple(self.values())[key]
        return super().__getitem__(key)


class Cursor:
    def __init__(self, cursor):
        self.cursor = cursor
        self.columns = [column[0] for column in cursor.description or ()]
        self.lastrowid = cursor.lastrowid
        self.rowcount = cursor.rowcount

    def fetchone(self):
        values = self.cursor.fetchone()
        return None if values is None else Row(zip(self.columns, values))

    def fetchall(self):
        return [Row(zip(self.columns, values)) for values in self.cursor.fetchall()]

    def __iter__(self):
        return iter(self.fetchall())


class Connection:
    def __init__(self, url, token):
        self.connection = libsql.connect(url, auth_token=token, _check_same_thread=False)
        self.execute("PRAGMA foreign_keys = ON")

    def execute(self, sql, parameters=()):
        try:
            return Cursor(self.connection.execute(sql, parameters))
        except ValueError as error:
            if "constraint failed" in str(error).lower():
                raise sqlite3.IntegrityError(str(error)) from error
            raise

    def executescript(self, sql):
        self.connection.executescript(sql)

    def commit(self):
        self.connection.commit()

    def rollback(self):
        self.connection.rollback()

    def close(self):
        self.connection.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        try:
            if exc_type is None:
                self.commit()
            else:
                with suppress(Exception):
                    self.rollback()
        finally:
            self.close()
