"""Local accounts and opaque server-side sessions."""

import hashlib
import hmac
import re
import secrets
from uuid import uuid4

import psycopg
from fastapi import HTTPException
from pydantic import BaseModel, field_validator

EMAIL = re.compile(r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+$")
COOKIE = "pipeline_session"
SESSION_DAYS = 30


def normal_email(value):
    value = value.strip().lower()
    if len(value) > 254 or not EMAIL.fullmatch(value) or len(value.split("@", 1)[0]) > 64:
        raise ValueError("Введите корректный адрес электронной почты.")
    return value


def normal_password(value):
    if not 12 <= len(value) <= 128 or not any(c.isalpha() for c in value) or not any(c.isdigit() for c in value):
        raise ValueError("Пароль: от 12 до 128 символов, минимум одна буква и одна цифра.")
    return value


class RegisterRequest(BaseModel):
    name: str
    email: str
    password: str

    @field_validator("name")
    @classmethod
    def valid_name(cls, value):
        value = value.strip()
        if not value or len(value) > 80 or any(ord(char) < 32 for char in value):
            raise ValueError("Имя должно содержать от 1 до 80 символов.")
        return value

    @field_validator("email")
    @classmethod
    def valid_email(cls, value):
        return normal_email(value)

    @field_validator("password")
    @classmethod
    def valid_password(cls, value):
        return normal_password(value)


class LoginRequest(BaseModel):
    email: str
    password: str


class RenameRequest(BaseModel):
    name: str

    @field_validator("name")
    @classmethod
    def valid_name(cls, value):
        return RegisterRequest.valid_name(value)


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str

    @field_validator("new_password")
    @classmethod
    def valid_password(cls, value):
        return normal_password(value)


class ChangeEmailRequest(BaseModel):
    email: str
    current_password: str

    @field_validator("email")
    @classmethod
    def valid_email(cls, value):
        return normal_email(value)


def hash_password(password, salt=None):
    salt = salt or secrets.token_bytes(16)
    value = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=16384, r=8, p=1, dklen=32)
    return f"scrypt${salt.hex()}${value.hex()}"


def verify_password(password, stored):
    try:
        kind, salt, _ = stored.split("$")
        if kind != "scrypt" or len(password) > 128:
            return False
        return hmac.compare_digest(hash_password(password, bytes.fromhex(salt)), stored)
    except (ValueError, TypeError):
        return False


DUMMY_PASSWORD_HASH = hash_password("unavailable-account-123", bytes(16))


def token_hash(token):
    return hashlib.sha256(token.encode("ascii")).hexdigest()


class Accounts:
    def __init__(self, repository):
        self.repository = repository

    def register(self, data):
        user_id, password = uuid4(), hash_password(data.password)
        try:
            with self.repository.connect() as connection:
                connection.execute("SELECT pg_advisory_xact_lock(1262537244)")
                first = connection.execute("SELECT NOT EXISTS(SELECT 1 FROM users) AS first").fetchone()["first"]
                user = connection.execute(
                    "INSERT INTO users(id,email,name,password_hash) VALUES (%s,%s,%s,%s) RETURNING id,email,name",
                    (user_id, data.email, data.name, password),
                ).fetchone()
                if first:
                    connection.execute("UPDATE projects SET owner_id=%s WHERE owner_id IS NULL", (user_id,))
                return user
        except psycopg.errors.UniqueViolation:
            raise HTTPException(409, "Аккаунт с такой почтой уже существует.") from None

    def login(self, data, client_ip):
        try:
            email = normal_email(data.email)
        except ValueError:
            email = ""
        with self.repository.connect() as connection:
            key = hashlib.sha256(f"{client_ip}:{email}".encode()).hexdigest()
            attempt = connection.execute(
                "INSERT INTO auth_login_attempts(identity_hash,attempts,expires_at) VALUES (%s,1,clock_timestamp()+interval '15 minutes') "
                "ON CONFLICT(identity_hash) DO UPDATE SET attempts=CASE WHEN auth_login_attempts.expires_at<clock_timestamp() THEN 1 ELSE auth_login_attempts.attempts+1 END, "
                "expires_at=CASE WHEN auth_login_attempts.expires_at<clock_timestamp() THEN clock_timestamp()+interval '15 minutes' ELSE auth_login_attempts.expires_at END RETURNING attempts", (key,)
            ).fetchone()
            user = connection.execute("SELECT id,email,name,password_hash FROM users WHERE email=%s", (email,)).fetchone()
        if attempt["attempts"] > 10:
            raise HTTPException(429, "Слишком много попыток. Попробуйте через 15 минут.")
        stored = user["password_hash"] if user else DUMMY_PASSWORD_HASH
        if not verify_password(data.password, stored) or not user:
            raise HTTPException(401, "Неверная почта или пароль.")
        with self.repository.connect() as connection:
            connection.execute("DELETE FROM auth_login_attempts WHERE identity_hash=%s", (key,))
        return {key: user[key] for key in ("id", "email", "name")}

    def new_session(self, user_id):
        token = secrets.token_urlsafe(32)
        with self.repository.connect() as connection:
            connection.execute("INSERT INTO user_sessions(token_hash,user_id,expires_at) VALUES (%s,%s,clock_timestamp() + interval '30 days')", (token_hash(token), user_id))
        return token

    def session_user(self, token):
        if not token or len(token) > 100 or not re.fullmatch(r"[A-Za-z0-9_-]+", token):
            return None
        with self.repository.connect() as connection:
            return connection.execute("SELECT u.id,u.email,u.name FROM users u JOIN user_sessions s ON s.user_id=u.id WHERE s.token_hash=%s AND s.expires_at>clock_timestamp()", (token_hash(token),)).fetchone()

    def logout(self, token):
        if token:
            with self.repository.connect() as connection:
                connection.execute("DELETE FROM user_sessions WHERE token_hash=%s", (token_hash(token),))

    def rename(self, user_id, name):
        with self.repository.connect() as connection:
            return connection.execute("UPDATE users SET name=%s WHERE id=%s RETURNING id,email,name", (name, user_id)).fetchone()

    def change_password(self, user_id, current_password, new_password):
        with self.repository.connect() as connection:
            user = connection.execute("SELECT password_hash FROM users WHERE id=%s", (user_id,)).fetchone()
            if user is None or not verify_password(current_password, user["password_hash"]):
                raise HTTPException(401, "Неверный текущий пароль.")
            connection.execute("UPDATE users SET password_hash=%s WHERE id=%s", (hash_password(new_password), user_id))
            connection.execute("DELETE FROM user_sessions WHERE user_id=%s", (user_id,))

    def change_email(self, user_id, current_password, email):
        try:
            with self.repository.connect() as connection:
                user = connection.execute("SELECT password_hash FROM users WHERE id=%s", (user_id,)).fetchone()
                if user is None or not verify_password(current_password, user["password_hash"]):
                    raise HTTPException(401, "Неверный пароль.")
                return connection.execute(
                    "UPDATE users SET email=%s WHERE id=%s RETURNING id,email,name",
                    (email, user_id),
                ).fetchone()
        except psycopg.errors.UniqueViolation:
            raise HTTPException(409, "Аккаунт с такой почтой уже существует.") from None
