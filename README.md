# ORCA WebUI

Веб-интерфейс для расчётов ORCA. Здесь можно готовить и ставить задания в очередь, следить за ходом расчётов и скачивать результаты. Вычисления выполняют агенты на Linux-узлах с ORCA.

## Локальная разработка

Для запуска интерфейса нужны Docker с Compose, Python 3.13, uv и Node.js 24 с npm. PostgreSQL работает в Docker, а FastAPI и Vite подхватывают изменения кода локально. ORCA и агент понадобятся для выполнения расчётов.

### Первый запуск

Из корня проекта создайте локальную конфигурацию и установите зависимости frontend. Команда попросит придумать пароль для пользователя `dev`.

```bash
(
  set -eC
  umask 077
  mkdir -p local-data/dev/files
  orca_dev_hash=$(uv run --project backend --locked python -m orca_server.config hash-password)
  cat > local-data/dev/config.toml <<EOF
[server]
public_origin = "http://localhost:5173"
file_root = "$PWD/local-data/dev/files"

[database]
url = "postgresql://orca:orca@127.0.0.1:55432/orca"

[[users]]
username = "dev"
password_hash = "$orca_dev_hash"
EOF
)

npm --prefix frontend ci
```

### Запуск в двух терминалах

В первом терминале из корня проекта запустите PostgreSQL, миграции и FastAPI. Если в терминале заданы `ORCA_HOST` или `ORCA_DATABASE_URL` для другого стенда, снимите эти переменные перед запуском.

```bash
docker compose -f compose.yaml -f compose.dev.yaml up -d --wait db
export ORCA_CONFIG="$PWD/local-data/dev/config.toml"
uv run --project backend --locked alembic -c backend/alembic.ini upgrade head
uv run --project backend --locked uvicorn orca_server.main:app --reload --reload-dir backend/src
```

Во втором терминале из корня проекта запустите Vite.

```bash
npm --prefix frontend run dev -- --host localhost --port 5173 --strictPort
```

Откройте [http://localhost:5173](http://localhost:5173) и войдите как `dev`. Vite проксирует `/api` на FastAPI по адресу `127.0.0.1:8000`. Если меняете порт Vite, обновите `server.public_origin` в `local-data/dev/config.toml`. [Проверка готовности API](http://localhost:5173/api/v1/health/ready).

Остановите FastAPI и Vite через Ctrl+C. Команда ниже останавливает PostgreSQL с сохранением dev-данных в отдельном томе.

```bash
docker compose -f compose.yaml -f compose.dev.yaml stop db
```

## Установка на сервер

На Linux-сервере с Docker и Compose запустите мастер из каталога, где будет постоянно храниться проект.

```bash
sudo ./setup server
sudo orca-server status
```

Мастер попросит DNS-имя или IPv4-адрес сервера и данные первой учётной записи. Откройте WebUI по HTTPS на указанном адресе. Для установки агента создайте код в разделе **Компьютеры → Добавить узел**, затем запустите `sudo ./setup agent` на Linux-узле с systemd и установленной ORCA.

Для ручного запуска через `docker compose up` задайте `ORCA_HOST` в `.env` и подготовьте файл `deploy/config.toml`. Если после старого запуска на месте файла остался пустой каталог, удалите его командой `rmdir deploy/config.toml` перед настройкой. [Ручная настройка Compose](specs/001-orca-calculation-manager/quickstart.md#ручная-настройка).

## Документация

- [Развёртывание, подключение агентов и приёмочные проверки](specs/001-orca-calculation-manager/quickstart.md)
- [Резервное копирование и восстановление](deploy/backup/README.md)
- [Спецификация приложения](specs/001-orca-calculation-manager/spec.md)
