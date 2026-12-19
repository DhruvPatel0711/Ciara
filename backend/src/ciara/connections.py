"""Databases the user connected in the app. The fields are in the metadata DB; the password is only in Windows Credential Manager
(keyring) and is read back for one purpose, to connect. It is never logged, sent to the browser or put in an error."""

import re

import keyring
import keyring.errors

from .config import settings
from .db import Connection, SessionLocal

SERVICE = "Ciara database"
LOCAL = {"localhost", "127.0.0.1", "::1"}
_scratch: dict[str, str] = {}  # tests, gold, demo and e2e run on a throwaway database: their passwords never reach the real store


class ConnectionProblem(Exception):
    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


def set_password(name: str, password: str) -> None:
    if settings.throwaway_db:
        _scratch[name] = password
        return
    try:
        keyring.set_password(SERVICE, name, password)
    except keyring.errors.KeyringError:
        raise ConnectionProblem("Windows Credential Manager did not take the password, so nothing was saved.")


def get_password(name: str) -> str | None:
    if settings.throwaway_db:
        return _scratch.get(name)
    try:
        return keyring.get_password(SERVICE, name)
    except keyring.errors.KeyringError:
        return None


def drop_password(name: str) -> None:
    if settings.throwaway_db:
        _scratch.pop(name, None)
        return
    try:
        keyring.delete_password(SERVICE, name)
    except keyring.errors.PasswordDeleteError:
        pass  # already gone


def check(name: str, host: str, port: int, database: str, user: str) -> None:
    """Trust boundary. The name becomes part of a file name and of a watch's 'name:table'; a host is one host, never a list or a socket path."""
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 _-]{0,39}", name):
        raise ConnectionProblem("Give the connection a short name: letters, numbers, spaces, - or _.")
    if name in settings.db_sources:
        raise ConnectionProblem(f"'{name}' is already set up in DB_SOURCES. Pick another name.")
    if not re.fullmatch(r"[A-Za-z0-9._:-]{1,255}", host):
        raise ConnectionProblem("The server is a name or an address, for example localhost or db.example.com.")
    if not 1 <= port <= 65535:
        raise ConnectionProblem("The port is a number from 1 to 65535. PostgreSQL normally uses 5432.")
    if not database or not user or len(database) > 128 or len(user) > 128:
        raise ConnectionProblem("The database and the user are both needed.")


def login(host: str, port: int, database: str, user: str, password: str, encrypted: bool) -> dict:
    """What psycopg connects with. Online needs encryption unless the user turned that off; on this computer it is used when the server has it."""
    return {"host": host, "port": port, "dbname": database, "user": user, "password": password,
            "sslmode": "require" if encrypted and host.lower() not in LOCAL else "prefer"}


def saved(name: str) -> dict | None:
    with SessionLocal() as db:
        c = db.get(Connection, name)
    return login(c.host, c.port, c.database, c.user, get_password(name) or "", c.encrypted) if c else None
