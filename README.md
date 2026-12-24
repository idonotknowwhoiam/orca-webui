# ORCA WebUI

ORCA WebUI — общий веб-интерфейс для подготовки, запуска и мониторинга расчётов ORCA на нескольких вычислительных узлах. Исследователи работают с общими проектами и очередями под отдельными учётными записями. Вычисления выполняют агенты на Linux-узлах с установленной ORCA.

[Возможности](#возможности) · [Первый расчёт](#первый-расчёт) · [Установка](#сервер) · [Локальная разработка](#локальная-разработка) · [Проверки](#проверки)

## Возможности

- **Подготовка входных данных.** Загрузка файлов и папок с сохранением структуры, выбор и редактирование основного `.inp`.
- **Очереди по компьютерам.** Выбор узла, изменение порядка и перенос ожидающих заданий, пауза очереди, отмена и остановка расчётов. На одном узле одновременно выполняется один расчёт.
- **Зависимости между расчётами.** Выходной файл одного задания можно использовать как входной для другого. Зависимое задание ждёт результатов исходного.
- **Мониторинг и история.** Текущий лог, графики для поддерживаемых типов расчётов, проверки завершения и сходимости, исходный и фактически исполненный `.inp`, скачивание файлов каждой попытки.
- **Восстановление связи.** Агент продолжает запущенный расчёт при разрыве связи с сервером и возобновляет передачу после подключения. Повторный запуск создаёт отдельную попытку.

## Первый расчёт

1. Откройте **Проекты → Создать проект**, затем **Расчёты → Создать расчёт**.
2. Загрузите входные файлы или папку. Выберите нужный файл и нажмите **Основной .inp**. Если нужны результаты другого расчёта, добавьте их в разделе **Зависимости**.
3. Выберите подключённый компьютер и нажмите **Поставить в очередь**. После отправки входные файлы и зависимости фиксируются.
4. Откройте карточку задания, чтобы следить за прогрессом и логом. После сохранения результатов выберите нужную попытку и скачайте её файлы.

## Как устроен проект

```mermaid
flowchart LR
    Browser["Браузер"] -->|HTTPS| Caddy
    Agent["Агент на Linux-узле"] -->|HTTPS| Caddy
    Caddy --> App["FastAPI и Vue"]
    App --> DB["PostgreSQL"]
    App --> Files["Файловый том"]
    Agent --> ORCA["ORCA через systemd"]
```

Сервер отдаёт собранный интерфейс Vue и API. PostgreSQL хранит проекты, очереди и историю, а файловый том содержит входные данные, логи и результаты. Агент сам подключается к серверу, опрашивает свою очередь и передаёт файлы по HTTPS.

В серверном Compose PostgreSQL проходит проверку готовности, затем Alembic применяет миграции. После успешных миграций запускается приложение, а Caddy ждёт готовности приложения перед запуском. [Конфигурация Compose](compose.yaml).

| Каталог | Содержимое |
| --- | --- |
| [`frontend/`](frontend/) | Интерфейс на Vue 3 и TypeScript, сборка Vite и тесты Vitest |
| [`backend/`](backend/) | API на FastAPI, модели SQLAlchemy, миграции Alembic и тесты |
| [`agent/`](agent/) | Агент на Python, локальный журнал SQLite и службы systemd |
| [`deploy/`](deploy/) | Caddy, примеры конфигурации, команды оператора и резервное копирование |
| [`tests/`](tests/) | Сквозные тесты Playwright, интеграционные проверки и тестовые данные ORCA |
| [`specs/`](specs/001-orca-calculation-manager/) | Спецификация, модель данных, контракты API и сценарии приёмки |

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

### Сервер

На Linux-сервере с Docker, Compose v2 и системным Python 3.10 или новее запустите мастер из каталога, где будет постоянно храниться проект. Сервер должен быть доступен браузерам и вычислительным узлам.

```bash
sudo ./setup server
sudo orca-server status
```

Мастер попросит DNS-имя или IPv4-адрес сервера и данные первой учётной записи. Откройте WebUI по HTTPS на указанном адресе. Если выбрали внутренний TLS, экспортируйте сертификат командой `sudo orca-server ca > orca-caddy-root.crt` и настройте доверие к нему в браузере и на узлах. [Настройка HTTPS](specs/001-orca-calculation-manager/quickstart.md#1-предварительные-условия).

Для ручного запуска через `docker compose up` задайте `ORCA_HOST` в `.env` как имя или IPv4-адрес без схемы и порта. Подготовьте `deploy/config.toml` с учётными записями. Другой путь к файлу можно задать через `ORCA_CONFIG`. [Ручная настройка Compose](specs/001-orca-calculation-manager/quickstart.md#ручная-настройка).

### Вычислительный узел

Подготовьте Linux с systemd, ORCA 6.1 и совместимым MPI. Войдите под пользователем с правом регистрации агентов и создайте одноразовый код в разделе **Компьютеры → Добавить узел**. На вычислительном узле из корня проекта выполните команды.

```bash
sudo ./setup agent
sudo orca-agent check
sudo orca-agent status
```

Мастер запросит HTTPS-адрес сервера, код, путь к ORCA и лимиты ресурсов. При внутреннем TLS передайте путь к корневому сертификату. После регистрации проверьте в разделе **Компьютеры**, что узел на связи. [Установка и обслуживание агентов](specs/001-orca-calculation-manager/quickstart.md#3-установить-и-зарегистрировать-агентов).

## Эксплуатация

```bash
sudo orca-server status
sudo orca-server logs migrate app proxy
```

- **Готовность сервера.** Запрос к `/api/v1/health/ready` по адресу WebUI проверяет соединение с PostgreSQL, версию схемы и доступность файлового хранилища.
- **Ошибка при чтении `config.toml`.** Убедитесь, что это файл. Если старый Compose создал на его месте пустой каталог, удалите его командой `rmdir deploy/config.toml` перед ручной настройкой.
- **Вход в локальном режиме возвращает `invalid_origin`.** Открывайте тот адрес, который записан в `server.public_origin`, включая схему и порт. Для режима разработки используется `http://localhost:5173`.
- **Обновление.** Сделайте проверенную резервную копию и запустите `sudo ./setup server` из прежнего каталога проекта. Для обновления агента после завершения расчётов и передачи файлов используйте `sudo ./setup agent update`. [Развёртывание и обслуживание](specs/001-orca-calculation-manager/quickstart.md).
- **Резервное копирование.** Снимок включает PostgreSQL, файлы расчётов, TLS и конфигурацию. При восстановлении используйте согласованные данные одного снимка. [Настройка резервных копий и восстановление](deploy/backup/README.md).

## Проверки

Из корня проекта после установки зависимостей интерфейса выполните проверки его сборки и тесты пакетов.

```bash
npm --prefix frontend test
npm --prefix frontend run build
uv run --project agent --locked pytest agent/tests
uv run --project backend --locked pytest backend/tests/unit
```

Для тестов API и миграций запустите локальную dev-базу по инструкции выше. Тесты создают временные базы в этой PostgreSQL.

```bash
ORCA_TEST_DATABASE_URL=postgresql://orca:orca@127.0.0.1:55432/postgres \
  uv run --project backend --locked pytest backend/tests
```

Для сквозных сценариев Playwright и проверок systemd используется тестовый стенд. [Команды и параметры сквозных проверок](specs/001-orca-calculation-manager/quickstart.md#4-автоматизированные-проверки).

## Документация

- [Руководство по развёртыванию и сценарии приёмки](specs/001-orca-calculation-manager/quickstart.md)
- [Спецификация приложения](specs/001-orca-calculation-manager/spec.md) и [модель данных](specs/001-orca-calculation-manager/data-model.md)
- [API браузера](specs/001-orca-calculation-manager/contracts/browser-api.md) и [API агента](specs/001-orca-calculation-manager/contracts/agent-api.md)
