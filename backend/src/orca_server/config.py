"""Read-only server configuration and credential hashing commands."""

import argparse
import hashlib
import os
import re
from getpass import getpass
from pathlib import Path
import tomllib
from urllib.parse import urlsplit

from argon2 import extract_parameters, Type
from pydantic import BaseModel, ConfigDict, Field, SecretStr, ValidationError, field_validator, model_validator
from pwdlib import PasswordHash
from sqlalchemy.engine import URL, make_url


class ConfigError(ValueError):
    pass


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class ConfigModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)


class ServerSettings(ConfigModel):
    public_origin: str
    file_root: Path
    session_ttl_seconds: int = Field(default=43200, gt=0)
    heartbeat_seconds: int = Field(default=5, ge=2, le=60)
    chunk_bytes: int = Field(default=4 * 1024 * 1024, gt=0, le=64 * 1024 * 1024)

    @field_validator("public_origin")
    @classmethod
    def origin_only(cls, value: str) -> str:
        parts = urlsplit(value)
        if (
            parts.scheme not in {"https", "http"} or not parts.hostname
            or parts.username or parts.password or parts.path or parts.query or parts.fragment
            or (parts.scheme == "http" and parts.hostname not in {"localhost", "127.0.0.1", "::1"})
        ):
            raise ValueError("expected HTTPS origin or local HTTP development origin")
        # Access port to validate malformed port strings.
        _ = parts.port
        return value

    @field_validator("file_root")
    @classmethod
    def absolute_path(cls, value: Path) -> Path:
        if not value.is_absolute():
            raise ValueError("expected absolute file root")
        return value


class DatabaseSettings(ConfigModel):
    url: SecretStr | None = None
    host: str | None = None
    port: int = Field(default=5432, ge=1, le=65535)
    name: str | None = None
    user: str | None = None
    password: SecretStr | None = None
    password_file: Path | None = None

    @model_validator(mode="after")
    def validate_connection(self):
        if self.url is not None:
            if any(value is not None for value in (self.host, self.name, self.user, self.password, self.password_file)):
                raise ValueError("choose a database URL or host/user/name and credentials")
            try:
                url = make_url(self.url.get_secret_value())
                if url.drivername not in {"postgresql", "postgresql+psycopg"} or not url.database:
                    raise ValueError
            except Exception:
                raise ValueError("expected PostgreSQL database URL") from None
        elif not all((self.host, self.name, self.user)) or (self.password is None) == (self.password_file is None):
            raise ValueError("database needs connection settings and one password source")
        return self

    def connection_url(self) -> URL:
        if self.url is not None:
            return make_url(self.url.get_secret_value()).set(drivername="postgresql+psycopg")
        if self.password is not None:
            password = self.password.get_secret_value()
        else:
            try:
                password = self.password_file.read_text().rstrip("\r\n")
            except (OSError, UnicodeError):
                raise ConfigError("Cannot read database password file") from None
        if not password:
            raise ConfigError("Database password is empty")
        return URL.create(
            "postgresql+psycopg", username=self.user, password=password,
            host=self.host, port=self.port, database=self.name,
        )


class UserSettings(ConfigModel):
    username: str = Field(min_length=1, max_length=128)
    password_hash: SecretStr
    can_enroll_agents: bool = False

    @field_validator("password_hash")
    @classmethod
    def argon2id(cls, value: SecretStr) -> SecretStr:
        try:
            parameters = extract_parameters(value.get_secret_value())
            if parameters.type != Type.ID:
                raise ValueError
        except Exception:
            raise ValueError("expected Argon2id password hash") from None
        return value


class ComputerSettings(ConfigModel):
    name: str = Field(min_length=1, max_length=128)
    token_hash: SecretStr

    @field_validator("token_hash")
    @classmethod
    def sha256(cls, value: SecretStr) -> SecretStr:
        digest = value.get_secret_value()
        if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
            raise ValueError("expected lowercase SHA-256 token hash")
        return value


class Settings(ConfigModel):
    server: ServerSettings
    database: DatabaseSettings
    users: tuple[UserSettings, ...]
    computers: tuple[ComputerSettings, ...] = ()

    def can_enroll_agents(self, username: str) -> bool:
        return any(user.username == username and user.can_enroll_agents for user in self.users)

    @model_validator(mode="after")
    def unique_identities(self):
        usernames = {user.username for user in self.users}
        names = {computer.name for computer in self.computers}
        tokens = {computer.token_hash.get_secret_value() for computer in self.computers}
        if len(usernames) != len(self.users) or len(names) != len(self.computers) or len(tokens) != len(self.computers):
            raise ValueError("duplicate configured identity or computer credential")
        return self


def load_settings(path: Path | None = None) -> Settings:
    path = path or Path(os.environ.get("ORCA_CONFIG", "deploy/config.toml"))
    try:
        with path.open("rb") as file:
            data = tomllib.load(file)
    except (OSError, tomllib.TOMLDecodeError, UnicodeError):
        raise ConfigError("Cannot read server configuration TOML") from None
    if host := os.environ.get("ORCA_HOST"):
        host = host.lower()
        if not re.fullmatch(r"[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?", host):
            raise ConfigError("ORCA_HOST must be a DNS name or IPv4 address without a port")
        if isinstance(data.get("server"), dict):
            port = os.environ.get("ORCA_ORIGIN_PORT")
            data["server"]["public_origin"] = f"https://{host}" + (f":{port}" if port else "")
    database = data.get("database")
    if url := os.environ.get("ORCA_DATABASE_URL"):
        data["database"] = {"url": url}
    elif "ORCA_DB_PASSWORD" in os.environ and (
        database is None or (isinstance(database, dict) and database.get("host") == "db")
    ):
        data["database"] = {
            "host": "db",
            "name": os.environ.get("ORCA_DB_NAME", "orca"),
            "user": os.environ.get("ORCA_DB_USER", "orca"),
            "password": os.environ["ORCA_DB_PASSWORD"],
        }
    try:
        settings = Settings.model_validate(data)
        settings.database.connection_url()
        return settings
    except ValidationError as exc:
        fields = ", ".join(".".join(map(str, item["loc"])) or "configuration" for item in exc.errors(include_input=False, include_context=False))
        raise ConfigError(f"Invalid server configuration fields: {fields}") from None
    except ValueError:
        raise ConfigError("Invalid server configuration") from None


def main() -> None:
    parser = argparse.ArgumentParser(description="Server credential administration")
    parser.add_argument("command", choices=("hash-password", "hash-token"))
    args = parser.parse_args()
    credential = getpass("Password: " if args.command == "hash-password" else "Computer token: ")
    if not credential:
        parser.error("Credential is empty")
    if args.command == "hash-password":
        if credential != getpass("Repeat password: "):
            parser.error("Passwords differ")
        print(PasswordHash.recommended().hash(credential))
    else:
        print(token_hash(credential))


if __name__ == "__main__":
    main()
