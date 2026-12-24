# Implementation Plan: Менеджер расчётов ORCA (MVP)

**Branch**: `001-orca-calculation-manager` | **Date**: 2026-12-23 | **Spec**: [spec.md](spec.md)

## Summary

Управление расчётами ORCA на нескольких Linux-компьютерах из общей SPA, подготовка входных файлов и зависимых цепочек, очереди, прогресс/сходимость и история. Один управляющий FastAPI-сервер с PostgreSQL, постоянным файловым томом и статической сборкой Vue. Python-агенты с SQLite и systemd инициируют HTTPS-соединения к серверу, исполняют по одному расчёту за раз и сохраняют локальные данные до получения подтверждения сохранения. План охватывает все семь сценариев MVP и две группы потребителей API — веб-интерфейс и агенты. [Исходные технические условия](source-spec.md) обязательны наряду с [функциональной спецификацией](spec.md).

## Technical Context

**Language/Version**: Python 3.13 (сервер и агент), TypeScript, Node.js 24 LTS для сборки frontend, PostgreSQL 17. Устойчивые patch-релизы зависимостей закрепляются uv/npm lock-файлами и образами.

**Primary Dependencies**: FastAPI/Pydantic 2/Uvicorn, SQLAlchemy 2/psycopg 3, Alembic, pwdlib (Argon2id), httpx/psutil у агента, Python sqlite3. Vue 3/TypeScript/Vite/Vue Router/PrimeVue, CodeMirror 6, Apache ECharts. Docker Compose, Caddy; systemd на вычислительных узлах.

**Storage**: сервер PostgreSQL 17 — метаданные, история, FIFO-очереди, граф зависимостей, сессии, подтверждения доставки; постоянный файловый том — данные и логи. Агент SQLite WAL/synchronous=FULL для состояния и курсоров, постоянное рабочее пространство для входов/выходов. Восстановление из согласованной резервной копии DB + файлов + конфигурации. Ежедневный настраиваемый host timer и ручные копии, начальная цель RPO 24 часа для физической утраты при успешном расписании, status/журнал контролируют ошибку и просроченность.

**Testing**: pytest unit/API/интеграция с настоящим PostgreSQL, тесты SQLite и восстановления; Vitest для значимых интерактивных компонентов и polling, Playwright для общих очередей/интерфейса; два Linux-агента с настоящим systemd, тестовым заменителем ORCA и проверка реальной ORCA 6.1 на поддерживаемой машине. Контрактные тесты сериализации, переходов, повторов и загрузок.

**Target Platform**: Linux-сервер с Docker Compose (в разработке доступен Docker Engine/Desktop), Linux x86_64 с systemd, Python и установленной ORCA/MPI на вычислительных компьютерах. Современный браузер с поддержкой загрузки папок. Публичный сервер HTTPS, при внутреннем TLS доверие к CA на клиентских машинах.

**Project Type**: веб-приложение с односерверным Python-монолитом, статической Vue SPA и отдельным системным агентом на каждом вычислительном компьютере.

**Performance Goals**: начальный polling 2–5 с, один активный расчёт на компьютер, ограниченные по размеру части передачи (по умолчанию 4 MiB) и страницы лога/метрик. Целевые сценарии SC-001–016, два одновременно работающих пользователя и два компьютера; большие файлы обрабатываются потоково. Интервалы и размеры частей конфигурируются. SLA по объёму хранения/пропускной способности не указан в MVP.

**Constraints**: только ручное назначение компьютеров; передача инициируется агентом; локальные данные сохраняются при сбое/повторе/перезапуске; отмена и выдача транзакционно согласованы; доступ по токену и cookie-сессии, изоляция каталогов и процессов; успех только после полного подтверждённого сохранения и обязательных проверок; исходный и исполняемый .inp отдельно, новый attempt только по разрешённому retry. Базовое проверяемое окружение ORCA 6.1, с версионными fixtures и техническим статусом для неподдерживаемого формата. Распознанная обязательная проверка при отсутствии доказательства блокирует успешный исход.

**Scale/Scope**: весь MVP согласно spec.md и source-spec.md, 7 сценариев, 46 FR, 16 SC. Пользовательские сценарии порядкового приоритета включены в MVP.

## Constitution Check

*GATE: Initial evaluation before research and re-check after Phase 1 design.*

| Principle (constitution v1.0.0) | Initial check | Post-design evidence |
| --- | --- | --- |
| I. Data Preservation (NON-NEGOTIABLE) | PASS — долговечность серверных и агентских данных является явной целью | PASS — R4/R5/R7/R8/R11, immutable file manifests, fsync + durable receipt, replay, согласованная резервная копия и проверка восстановления SC-009–013, SC-016. |
| II. Reliable Operation | PASS — одна попытка на компьютер, понятные статусы | PASS — R2/R7/R9; data-model transitions, unique active indexes, идемпотентный протокол, проверка SC-005, SC-007–011, SC-013, SC-015. |
| III. Simplicity for Users | PASS — единый браузерный интерфейс | PASS — R10, UI contract, PrimeVue, ясные ошибки и причины блокировки, 5 вкладок, SC-003, SC-014. |
| IV. Proportionate Architecture | PASS — один сервер, PostgreSQL, автономный агент | PASS — R1/R2/R7/R11, один серверный код и один агентный пакет, обычный HTTPS polling, stateless HTTP handlers с сохранённой координацией. |
| V. Pragmatic Code Quality | PASS — тестирование в зависимости от рисков | PASS — R12, проверяемые модели/контракты, transaction/integration tests и реальная Linux/ORCA в quickstart; проверки сопоставлены со SC-001–016. |

В проектировании исключения из принципов не требуются. Итоговая проверка проводится на документах Phase 1; соответствие поведения будет подтверждаться тестами реализации.

## Project Structure

### Documentation (this feature)

```text
specs/001-orca-calculation-manager/
├── source-spec.md
├── spec.md
├── checklists/
│   └── requirements.md
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/
│   ├── browser-api.md
│   └── agent-api.md
└── tasks.md                       # Phase 2, следующий workflow
```

### Source Code (repository root)

```text
backend/
├── pyproject.toml
├── uv.lock
├── alembic.ini
├── migrations/
├── src/orca_server/
│   ├── admin.py                   # административная сверка состояния
│   ├── main.py                    # FastAPI, config, router и SPA assets
│   ├── config.py
│   ├── db.py
│   ├── models/
│   ├── api/                        # Pydantic DTOs и routers: browser/agent
│   ├── auth/
│   ├── jobs/                       # проекты, черновики, граф, очереди, lifecycle
│   ├── files/                      # потоковые transfers, manifests, storage
│   └── monitoring/                 # инкрементальный парсер, checks
└── tests/
    ├── unit/
    └── integration/

frontend/
├── package.json
├── package-lock.json
├── vite.config.ts
├── src/
│   ├── api/
│   ├── components/
│   ├── composables/
│   ├── pages/
│   └── router/
└── tests/

agent/
├── pyproject.toml
├── uv.lock
├── src/orca_agent/
│   ├── cli.py
│   ├── config.py
│   ├── state.py                   # SQLite и migrations совместимые с данными
│   ├── protocol.py
│   ├── runner.py                  # systemd unit, запуск и восстановление
│   └── transfers.py
├── systemd/
│   ├── orca-agent.service
│   ├── orca-attempt@.service
│   └── install.sh
└── tests/

tests/
├── fixtures/orca/                 # разрешённые fixture-входы/выходы, test executable
├── integration/                   # сервер + агенты, fault-injection и backup/restore
└── e2e/                           # Playwright

deploy/
├── Caddyfile
├── config.example.toml
└── backup/                        # согласованное сохранение, restore runbook
    ├── orca-webui-backup.service
    └── orca-webui-backup.timer
Dockerfile                         # multi-stage Vue -> Python app
compose.yaml                        # app/db/migrate/proxy
```

**Structure Decision**: отдельные пакеты backend и agent нужны для установки и тестирования на разных Linux-компьютерах. Frontend собирается как статическая часть того же server image и общается с FastAPI через один HTTPS origin. Модули сгруппированы по обязанностям приложения. Каталоги и файлы дерева предназначены для реализации в следующем workflow.

## Phase 0 — Research

Решения зафиксированы в [research.md](research.md) (R1–R12). Разрешены формат/версии стека, транзакционная выдача, сессии/токены, устойчивость файлов и зависимостей, протокол передачи и повторов, Linux-процессы и изоляция, базовые правила ORCA, клиентские компоненты и сборка, бэкап и проверки. Проверка конкретных версий ORCA/MPI, системных ограничений и больших бинарных файлов относится к приёмочным сценариям, а не к неопределённому выбору стека.

## Phase 1 — Design & Contracts

### Архитектура и границы процессов

```mermaid
flowchart TB
    UI[Browser / Vue SPA] -->|HTTPS| Proxy[Caddy]
    Proxy --> App[FastAPI / Uvicorn]
    App --> PG[(PostgreSQL)]
    App --> Files[(Persistent file volume)]
    Agent1[Python agent 1 / SQLite] -->|HTTPS poll + data| Proxy
    Agent2[Python agent 2 / SQLite] -->|HTTPS poll + data| Proxy
    Agent1 --> U1[systemd attempt unit]
    Agent2 --> U2[systemd attempt unit]
    U1 --> ORCA1[ORCA]
    U2 --> ORCA2[ORCA]
```

- PostgreSQL является источником истины о Job, очередях, графе, попытках и подтверждённых передачах. Файлы неизменяемых объектов сохраняются в отдельном томе, ссылка публикуется после устойчивой записи. Серверный монолит выполняет бизнес-операции и выдачу в ACID-транзакциях; очередь встроена в серверные транзакции.
- Агентский service опрашивает сервер, фиксирует полученную попытку и передаёт файлы, а независимая systemd attempt unit исполняет ORCA с конкретным рабочим деревом. UUID, boot ID, неизменяемый SQLite-снимок параметров/authorization ID и маркеры доверенных helpers позволяют восстановить статус без повторного исполнения. Каталог служебных метаданных и маркеров изолирован от execution UID ORCA. CLI сверки разрешает только проверенное восстановление состояния/идентичности, сохраняет аудит и блокирует выдачу при неопределённой активной попытке. Локальный SQLite журнал и файлы сохраняются до receipt, который подтверждает полный надёжно инвентаризированный набор результатов. Неопределённый состав файлов блокирует очистку каталога и выдачу терминальной квитанции для любого исхода расчёта.
- Сессионная авторизация веб-операций и индивидуальные токены агентов проверяются на входе. Ограничение доступа к данным попыток и каталогу процесса задано контрактами. UI отображает данные сервера; редактор черновика версионирован, подтверждения и ошибки видимы.
- Согласованная резервная копия PostgreSQL и файлового тома хранится отдельно, ежедневно по host timer и вручную после значимых результатов/перед миграцией. Отслеживаются timestamp последнего проверенного снимка, ошибки и превышение RPO 24 часа; сохраняются прежние успешные копии. Перед миграцией проверяются контрольные суммы снимка. Порядок восстановления после сбоя описан в `deploy/backup/README.md`. Удаление файлов после разрешённого удаления Job сериализует создание/снятие ссылок и отметку deleting под row lock FileBlob, unlink после commit. Незавершённые загрузки черновика можно возобновить по SHA/offset или явно отменить. Полная квитанция сохраняется до подтверждённой очистки агентом и явного удаления Job, затем допустима минимальная запись ID/digests для сверки.
- Parser использует реальные выходы ORCA, отдельные технический статус и результаты проверок. При недоступных данных выводит известные значения/лог. Серверный цикл сверки FastAPI при рестарте восстанавливает контекст парсера повторным чтением сохранённого лога до parser_offset без повторных точек, продолжает обработку и подтверждённые операции очистки. Требуемые проверки распознанного вида сохраняются при неизвестной версии, их неподтверждённость блокирует успех и зависимые работы. Завершение попытки фиксируется вместе с устойчивой квитанцией после подтверждения полной инвентаризации, всех передач и обязательных проверок.

### Design artifacts

| Artifact | Purpose |
| --- | --- |
| [data-model.md](data-model.md) | PostgreSQL/SQLite сущности, уникальные ограничения, состояния, идемпотентность, файловый lifecycle и инварианты. |
| [contracts/browser-api.md](contracts/browser-api.md) | Web API, UI routes, загрузка и модификация черновиков, очередь, история и мониторинг. |
| [contracts/agent-api.md](contracts/agent-api.md) | Outbound agent API, launch/stop, согласование попыток, byte offsets, манифест, receipt и локальный CLI/systemd. |
| [quickstart.md](quickstart.md) | Целевые команды установки/проверки и приёмочные сценарии для всей системы. |

### Декомпозиция реализации для последующего tasks workflow

| Slice | Scope | Acceptance target |
| --- | --- | --- |
| Основа и US1 | Миграции, config/auth, проект/Job/черновик, file/storage, компьютер/agent registration (минимальный вертикальный путь), очередь/выдача, systemd запуск, result receipt, браузерный редактор и доступ к результату | SC-003–004, базовые SC-002, SC-011 |
| US2 | Второй пользователь/компьютер, shared views, resource config, computer status, credentials и scope | SC-001–002, SC-015 |
| US3 | FIFO, pause/resume, reorder, move, cancel/stop, ревизии и конкурентные проверки | SC-005 |
| US4 | Вся матрица recovery, журнал агента, повтор/перезапуск, длительные загрузки, backup/restore, миграции | SC-009–011, SC-013, SC-016 |
| US5 | Граф, подготовленный снимок, пересылка зависимых файлов, missing/error/blocked, удаление с защитой | SC-006–007, SC-012 |
| US6 | Парсеры поддерживаемых групп ORCA, проверки, инкрементальный лог/графики, реальные fixtures | SC-008, SC-007 |
| US7 | Dashboard, Jobs/Computers, вкладки и история, archive/delete, два пользовательских контекста | SC-014, SC-012, SC-015 |

Широкие сквозные свойства сохранности/изоляции внедряются уже в вертикальном срезе US1, расширяются и проверяются в остальных. Все сценарии обязательны для заявленного MVP. `tasks.md` сформирует следующий workflow.

## Complexity Tracking

Нарушений конституции, требующих обоснования, нет. Сложность связанных с достоверностью попыток, сохранением файлов и защитой процессов механизмов прямо следует из FR-012–017, FR-019–034, FR-041 и FR-046. Успех MVP определяется проверками [quickstart](quickstart.md).
