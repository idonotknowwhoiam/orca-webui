---

description: "Задачи реализации MVP менеджера расчётов ORCA"
---

# Tasks: Менеджер расчётов ORCA (MVP)

**Input**: [spec.md](spec.md), [source-spec.md](source-spec.md) и проектные документы каталога `specs/001-orca-calculation-manager/`.

**Prerequisites**: [plan.md](plan.md), [research.md](research.md), [data-model.md](data-model.md), [browser-api.md](contracts/browser-api.md), [agent-api.md](contracts/agent-api.md), [quickstart.md](quickstart.md), [конституция v1.0.0](../../.specify/memory/constitution.md).

**Tests**: Включены проверки, требуемые спецификацией, планом и конституцией. При написании нового проверочного сценария сначала фиксируется ожидаемое поведение и подтверждается отсутствие необходимой реализации, затем реализуются связанные изменения и прогоняются соответствующие проверки. Реализация и её тесты входят в один логический коммит.

**Organization**: Задачи сгруппированы по зависимостям и семи пользовательским сценариям в порядке приоритета. Все семь историй входят в согласованный объём MVP. T001–T047 обеспечивают первый запускаемый вертикальный срез.

## Format: `[ID] [P?] [Story] Description`

- `TNNN` — последовательный ID.
- `[P]` — задачи в указанной ниже параллельной группе можно выполнить одновременно после выполнения её предпосылок, в разных файлах.
- `[US1]`–`[US7]` — соответствие User Story из spec.md.
- Если параллельная группа не указана, выполняются задачи предыдущего номера/фазы. Результат группы интегрируется до следующих зависящих задач.

## Path Conventions

- `backend/src/orca_server/` — монолит FastAPI, `backend/migrations/` — Alembic, `backend/tests/` — pytest/API/DB.
- `frontend/src/` — Vue 3 SPA, `frontend/tests/` — Vitest, `tests/e2e/` — Playwright.
- `agent/src/orca_agent/`, `agent/systemd/`, `agent/tests/` — агент, SQLite, systemd service и тесты.
- `tests/fixtures/orca/` и `tests/integration/` — общие ORCA fixtures и Linux end-to-end.
- `Dockerfile`, `compose.yaml`, `deploy/` — развёртывание, конфигурация и backup/restore.

Пути указаны относительно корня репозитория. Ссылки на `data-model.md` при создании схемы перечисляют точные поля, включая обязательность/nullability, типы, enum, FK, уникальность и другие канонические ограничения. Контракты и план определяют поведение, а SC определяют проверку. Ссылки на R1–R12 относятся к research.md.

## Phase 1: Setup (Shared Infrastructure)

**Goal** — Создать минимальную структуру трёх пакетов и тестового окружения согласно [plan.md](plan.md).

- [X] T001 [P] Инициализировать пакет FastAPI/Pydantic 2/Uvicorn, SQLAlchemy 2/psycopg 3/Alembic, pwdlib и pytest на Python 3.13, закрепить версии в `backend/pyproject.toml`, `backend/uv.lock` и создать `backend/src/orca_server/__init__.py` (R1).
- [X] T002 [P] Инициализировать Vue 3 + TypeScript + Vite, Vue Router, PrimeVue, CodeMirror 6, Apache ECharts, Vitest и Playwright на Node 24 с lock-файлом в `frontend/package.json`, `frontend/package-lock.json`, `frontend/vite.config.ts`, `frontend/tsconfig.json` и `frontend/index.html` (R10).
- [X] T003 [P] Инициализировать Python-пакет агента с HTTPX, psutil, sqlite3 и console entry point orca-agent; закрепить зависимости в `agent/pyproject.toml`, `agent/uv.lock` и `agent/src/orca_agent/__init__.py` (R1, R7–R8).
- [X] T004 [P] Настроить исключения для конфигураций/секретов, кэшей, .venv, node_modules, dist, локальных томов и sqlite в `.gitignore` и безопасный образец регистрации users/computers/DB/public origin в `deploy/config.example.toml` (R3, R11).
- [X] T005 Создать Docker Compose с db (PostgreSQL 17), one-shot migrate, app и proxy, постоянными раздельными томами DB/files/TLS и health dependencies; multi-stage Vue→Python образ и Caddy HTTPS/same-origin в `compose.yaml`, `Dockerfile`, `deploy/Caddyfile` (FR-001, R11).
- [X] T006 Подготовить управляемый тестовый заменитель ORCA с режимами малой работы, задержки, больших бинарных данных, ошибки/прерывания, независимыми stdout/stderr и сохранением артефактов; первый набор SCF/SP fixtures с эталонными значениями в `tests/fixtures/orca/fake_orca.py`, `tests/fixtures/orca/scf/README.md`, `tests/fixtures/orca/scf/converged.out`, `tests/fixtures/orca/scf/unconverged.out` (R12); реальные логи добавлять только с разрешённым происхождением.
- [X] T007 Настроить pytest fixtures для изолированного PostgreSQL/файловых корней, SQLite и API-клиентов, Playwright конфигурацию с testDir и двумя контекстами, сквозной fixture для двух агентов и test executable в `backend/tests/conftest.py`, `agent/tests/conftest.py`, `tests/integration/conftest.py`, `frontend/playwright.config.ts` и `frontend/tests/setup.ts` (R12, quickstart §4).

**Checkpoint** — Lock-файлы закреплены, тестовое окружение воспроизводимо, compose config --quiet валиден. Контейнеры приложения запускаются после появления foundational app и миграций.

---

## Phase 2: Foundational (Blocking Prerequisites)

**Goal** — Общие транзакции, аутентификация, конфигурация, API/SPA bootstrap и минимальные безопасные хранилища. Завершить до пользовательских сценариев.

### Foundation tests

> Подготовить сценарии до соответствующего поведения. Для fixture-сценариев сначала подготовить входы/эталоны, проверить ожидаемое падение и после реализации пройти те же тесты.

- [X] T008 [P] Добавить контрактные проверки `/session`, Origin/CSRF, expiry/revocation, ручной конфигурации двух учёток и токенов, scope агента на уровне auth dependency/тестового маршрута и корректных JSON ошибок в `backend/tests/integration/test_identity_contract.py` (FR-002–003, SC-001, SC-015).
- [X] T009 [P] Добавить тест миграций на реальном PostgreSQL, readiness при недоступной DB/томе, отклонения неверной конфигурации и сохранения зарегистрированных ID после рестарта в `backend/tests/integration/test_bootstrap.py` (FR-001, FR-030, SC-013, SC-016).

### Foundational implementation

- [X] T010 Реализовать config/env/secret loading, валидацию TOML и CLI hash-password/hash-token для интерактивного ручного администрирования в `backend/src/orca_server/config.py`; конфигурация read-only и masked diagnostics (R3, FR-002–003).
- [X] T011 Настроить SQLAlchemy engine, per-use-case Session.begin/rollback/commit, фиксированную transaction advisory lock для изменений очереди/графа, UUID/UTC/int64 types, Alembic env/registry в `backend/src/orca_server/db.py`, `backend/src/orca_server/models/__init__.py`, `backend/alembic.ini` и `backend/migrations/env.py` (R1–R2).
- [X] T012 Создать SQLAlchemy модели User, Session, Computer с полями и ограничениями [data-model.md](data-model.md) (`User.id`, `User.username`, `User.password_hash`, `User.active`, `User.created_at`), [data-model.md](data-model.md) (`Session.id`, `Session.user_id`, `Session.token_hash`, `Session.csrf_token`, `Session.created_at`, `Session.expires_at`), [data-model.md](data-model.md) (`Computer.id`, `Computer.name`, `Computer.token_hash`, `Computer.active`, `Computer.installation_id`, `Computer.last_seen_at`, `Computer.orca_version`, `Computer.configured_cores`, `Computer.configured_memory_mib`, `Computer.cpu_pct`, `Computer.ram_used_bytes`, `Computer.ram_total_bytes`, `Computer.disk_free_bytes`, `Computer.disk_total_bytes`, `Computer.health_message`, `Computer.observed_at`, `Computer.queue_paused`, `Computer.queue_revision`, `Computer.reconciliation_required`, `Computer.reconciliation_reason`) в `backend/src/orca_server/models/identity.py`; уникальности, FK, nullable telemetry, credential hash, expiry и очередь.
- [X] T013 Добавить миграцию identity со всеми FK/unique/index constraints и сохранением existing IDs в `backend/migrations/versions/0001_identity.py`; проверить upgrade/rollback в тестовой DB.
- [X] T014 Реализовать атомарную синхронизацию ручных users/computers при старте, Argon2id и случайные opaque sessions, отключение/смену credentials с отзывом сессий и сохранением истории, в `backend/src/orca_server/auth/identity.py`; токены агента проверять только для зарегистрированного компьютера, binding installation_id без перепривязки активной установки (FR-002–003, R3).
- [X] T015 Реализовать browser cookie session, configured Origin/CSRF и rate limit входа, agent bearer и общие authenticated dependencies с запретом доступа к чужому scope в `backend/src/orca_server/auth/dependencies.py`, `backend/src/orca_server/api/session.py`; события и ошибки без секретов (FR-002–003, SC-015).
- [X] T016 Создать API FastAPI `/api/v1` с router registration, Pydantic error/DTO conventions, lifespan/config/sessions и health/live/ready, structured JSON/статические Vue assets с UI fallback в `backend/src/orca_server/main.py`, `backend/src/orca_server/api/errors.py`, `backend/src/orca_server/api/health.py` (FR-001, R1, R11).
- [X] T017 Реализовать общую проверку canonical POSIX relative path, parent-relative разрешение внутри корня, конфликт файл/каталог, regular/no-follow без symlink/hardlink, серверные физические storage keys по ID и тесты path validation в `backend/src/orca_server/files/paths.py`, `backend/tests/unit/test_paths.py` (FR-012, R6).
- [X] T018 Создать Vue shell, Vue Router, login/logout, same-origin типизированный fetch client с CSRF, понятными 401/409/error states и основные routes в `frontend/src/main.ts`, `frontend/src/App.vue`, `frontend/src/router/index.ts`, `frontend/src/api/client.ts`, `frontend/src/pages/Login.vue` (FR-001–003).
- [X] T019 Проверить foundational tests, чистую DB migration и повторный start app/proxy из `compose.yaml`; проверить login/logout, CSRF, DB readiness, отсутствие секретов в ответах и сохранение пользователей/компьютеров в `backend/tests/integration/test_bootstrap.py`, `backend/tests/integration/test_identity_contract.py`.

**Checkpoint** — Сервис отвечает по HTTPS, схема identity создана и переживает рестарт. Два ручных пользователя и зарегистрированные компьютеры сохраняют свои ID; UI и API доступны через общую origin с проверенной авторизацией.

---

## Phase 3: User Story 1 - Подготовка и выполнение самостоятельного расчёта (Priority: P1)

**Goal** — Рабочий вертикальный срез: один компьютер, один пользователь, отдельный проект/черновик, безопасные файлы, фиксированная очередь, systemd ORCA, результат и исходный лог/исполненный .inp. Сохранность и верификация файлов обязательны уже в этом срезе.

**Independent Test** — Создать проект и Job, загрузить папку с вложенными файлами, отредактировать .inp, выбрать компьютер, запустить SCF/SP, дождаться receipt, сверить оригинал/исполненный вход и SHA-256 результатов. Проверить отказ при неверной ссылке/редактировании после submit. SC-003–004, базовые SC-002 и SC-011.

### Tests for User Story 1

> Подготовить сценарии до соответствующего поведения. Для fixture-сценариев сначала подготовить входы/эталоны, проверить ожидаемое падение и после реализации пройти те же тесты.

- [X] T020 [P] [US1] Написать browser API контрактные и DB integration тесты проектов, draft CRUD, transfer begin/status/chunk/complete, resume/abandon после reload, hash/offset, publish/abandon race, folder paths, revision/conflict, freeze/submit с pending transfer и доступа к попытке/файлам в `backend/tests/integration/test_draft_contract.py` (FR-007–012, FR-040, SC-003).
- [X] T021 [P] [US1] Написать agent API контрактные тесты poll/assignment, accept, input manifest/range, authorize/events, logs/manifest/transfers/seal/finalize/receipt, отказ в finalize при inventory_incomplete для любого исхода и повторе устаревшего подтверждения и wrong attempt scope в `backend/tests/integration/test_attempt_contract.py` (FR-004, FR-019, FR-022–026, FR-031–033, SC-004, SC-011).
- [X] T022 [P] [US1] Написать unit/agent integration тесты resource rewrite, local state/unique launch, immutable descriptor + authorization across config change/restart, sandbox paths/marker tampering, SHA prefix, неполное перечисление/чтение обычного файла, запрет manifest/finalize/cleanup при неполной инвентаризации, post-receipt сверку оставшихся файлов и исходов тестового executable в `agent/tests/test_single_attempt.py`, `agent/tests/test_orca_input.py` (FR-022–024, FR-033, FR-046).
- [X] T023 [P] [US1] Написать Playwright сценарий на SCF/SP и nested upload: create, edit, submit, progress, сравнение двух .inp и скачивание в `tests/e2e/us1_single_calculation.spec.ts` (SC-003–004).

### Implementation for User Story 1

- [X] T024 [P] [US1] Создать SQLAlchemy Project, Job, Dependency, Manifest, ManifestEntry и UserAction, включая неизменяемые манифесты, FK/nullable provenance, deferrable UNIQUE позицию и revision, по [data-model.md](data-model.md) (`Project.id`, `Project.name`, `Project.description`, `Project.created_by`, `Project.created_at`), [data-model.md](data-model.md) (`Job.id`, `Job.project_id`, `Job.author_id`, `Job.title`, `Job.created_at`, `Job.updated_at`, `Job.revision`, `Job.state`, `Job.computer_id`, `Job.queue_position`, `Job.main_input_path`, `Job.draft_manifest_id`, `Job.frozen_manifest_id`, `Job.prepared_manifest_id`, `Job.latest_attempt_id`, `Job.archived_at`), [data-model.md](data-model.md) (`Dependency.id`, `Dependency.target_job_id`, `Dependency.source_job_id`, `Dependency.source_job_uuid`, `Dependency.source_job_label`, `Dependency.source_path`, `Dependency.target_path`, `Dependency.canonical_target_path`), [data-model.md](data-model.md) (`Manifest.id`, `Manifest.kind`, `Manifest.job_id`, `Manifest.attempt_id`, `Manifest.created_at`, `Manifest.sealed_at`, `Manifest.digest`, `Manifest.declared_entries`, `Manifest.diagnostics`), [data-model.md](data-model.md) (`ManifestEntry.id`, `ManifestEntry.manifest_id`, `ManifestEntry.relative_path`, `ManifestEntry.file_kind`, `ManifestEntry.blob_id`, `ManifestEntry.source_job_uuid`, `ManifestEntry.source_attempt_uuid`, `ManifestEntry.source_path`, `ManifestEntry.source_digest`), [data-model.md](data-model.md) (`UserAction.id`, `UserAction.actor_id`, `UserAction.target_kind`, `UserAction.target_uuid`, `UserAction.action`, `UserAction.happened_at`, `UserAction.details`) в `backend/src/orca_server/models/jobs.py`. FK/relationship к другим модулям задать через строковые имена таблиц/классов, реестр подключается отдельной задачей. Dependency пока поддерживает пустой набор, полное управление и проверка графа в US5.
- [X] T025 [P] [US1] Создать SQLAlchemy FileBlob, FileTransfer, LogStream с ownership, composite PK/unique и offset constraints по [data-model.md](data-model.md) (`FileBlob.id`, `FileBlob.storage_key`, `FileBlob.size_bytes`, `FileBlob.sha256`, `FileBlob.created_at`, `FileBlob.state`), [data-model.md](data-model.md) (`FileTransfer.id`, `FileTransfer.owner_kind`, `FileTransfer.owner_uuid`, `FileTransfer.file_kind`, `FileTransfer.relative_path`, `FileTransfer.total_bytes`, `FileTransfer.sha256`, `FileTransfer.committed_offset`, `FileTransfer.blob_id`, `FileTransfer.state`, `FileTransfer.created_at`, `FileTransfer.updated_at`, `FileTransfer.client_transfer_id`, `FileTransfer.expected_revision`, `FileTransfer.published_entry_uuid`, `FileTransfer.published_revision`), [data-model.md](data-model.md) (`LogStream.attempt_id`, `LogStream.channel`, `LogStream.committed_offset`, `LogStream.final_blob_id`, `LogStream.parser_offset`, `LogStream.updated_at`) в `backend/src/orca_server/models/storage.py`. Использовать строковые FK, реестр подключается отдельной задачей.
- [X] T026 [P] [US1] Создать SQLAlchemy Attempt, AttemptReceipt, AttemptEvent с двумя частичными UNIQUE активных попыток, уникальным номером, receipt вне удаления Job, scoped IDs и событиями seq/digest по [data-model.md](data-model.md) (`Attempt.id`, `Attempt.job_id`, `Attempt.number`, `Attempt.computer_id`, `Attempt.installation_id`, `Attempt.prepared_manifest_id`, `Attempt.result_manifest_id`, `Attempt.state`, `Attempt.reserved_at`, `Attempt.accepted_at`, `Attempt.launch_authorized_at`, `Attempt.authorization_id`, `Attempt.executed_input_sha256`, `Attempt.started_at`, `Attempt.process_finished_at`, `Attempt.finalized_at`, `Attempt.orca_version`, `Attempt.nprocs`, `Attempt.memory_budget_mib`, `Attempt.maxcore_mib`, `Attempt.stop_requested_at`, `Attempt.stop_command_id`, `Attempt.stop_requested_by`, `Attempt.exit_code`, `Attempt.signal`, `Attempt.termination_reason`, `Attempt.technical_status`, `Attempt.last_event_seq`, `Attempt.last_event_digest`, `Attempt.receipt_id`, `Attempt.receipt_digest`), [data-model.md](data-model.md) (`AttemptReceipt.receipt_id`, `AttemptReceipt.attempt_uuid`, `AttemptReceipt.job_uuid`, `AttemptReceipt.computer_id`, `AttemptReceipt.installation_id`, `AttemptReceipt.manifest_id`, `AttemptReceipt.manifest_digest`, `AttemptReceipt.receipt_digest`, `AttemptReceipt.outcome`, `AttemptReceipt.finalized_at`, `AttemptReceipt.file_descriptors`, `AttemptReceipt.technical_status`, `AttemptReceipt.checks`, `AttemptReceipt.acknowledged_at`), [data-model.md](data-model.md) (`AttemptEvent.attempt_id`, `AttemptEvent.seq`, `AttemptEvent.kind`, `AttemptEvent.timestamp`, `AttemptEvent.payload_digest`, `AttemptEvent.payload`) в `backend/src/orca_server/models/attempt.py`. Использовать строковые FK, реестр подключается отдельной задачей.
- [X] T027 [US1] Создать SQLAlchemy MetricSample, ResultCheck с unique по offset и ordinal, cursor, finite numbers, required status/evidence и FK по [data-model.md](data-model.md) (`MetricSample.id`, `MetricSample.attempt_id`, `MetricSample.channel`, `MetricSample.source_offset`, `MetricSample.sample_ordinal`, `MetricSample.kind`, `MetricSample.stage`, `MetricSample.iteration`, `MetricSample.point`, `MetricSample.value`, `MetricSample.unit`, `MetricSample.observed_at`), [data-model.md](data-model.md) (`ResultCheck.attempt_id`, `ResultCheck.check_key`, `ResultCheck.required`, `ResultCheck.status`, `ResultCheck.evidence`, `ResultCheck.checked_at`) в `backend/src/orca_server/models/monitoring.py`; зарегистрировать модели в `backend/src/orca_server/models/__init__.py`.
- [X] T028 [US1] Создать migration 0002 для Job/Dependency/Manifest/Attempt/Receipt/Event/Action и storage/checks/metrics с корректным порядком cyclic FK, partial indexes, deferrable unique, nullable history и constraints в `backend/migrations/versions/0002_calculations.py`; тест upgrade реальной DB из 0001.
- [X] T029 [US1] Реализовать файловый backend для bytes/part, bounded streaming, per-object serialization, fsync before durable offset/rename+directory fsync, SHA-256 и storage keys только по server ID, защита от неподтверждённого хвоста и immutable committed blob в `backend/src/orca_server/files/storage.py` (R4, FR-012, FR-031–034).
- [X] T030 [US1] Реализовать transfer service, begin/idempotent status, chunk с offset/size/hash и 409 cursor, complete с full digest, pending list/resume по SHA/offset после reload, явный abandon с revision и гонкой publish/submit, безопасная publication draft после проверки revision и receipt повторного complete, log append/seal, в `backend/src/orca_server/files/transfers.py`, `backend/src/orca_server/files/logs.py` (FR-009–011, FR-031–033, R4, contract chunk transfer).
- [X] T031 [US1] Реализовать canonical digest input/result manifest, immutable prepared/frozen/result links, row lock FileBlob FOR UPDATE при каждом создании/снятии ссылки (ManifestEntry/FileTransfer/LogStream), validate regular paths, logical entries, file list/read/download by scoped IDs и pin references в `backend/src/orca_server/files/manifests.py` (FR-011–012, FR-016, FR-040, R4–R6).
- [X] T032 [US1] Реализовать создание/чтение Project и Job draft, optional description, named Job, revision, выбор main .inp/compute node, upload/remove/edit file и audit действий пользователя в `backend/src/orca_server/jobs/drafts.py`, `backend/src/orca_server/jobs/audit.py` (FR-007–009, FR-008).
- [X] T033 [US1] Реализовать серверную распознаваемую проверку ORCA references (xyzfile/moinp/Hessian/NEB с диагностикой поддерживаемых конструкций), основной .inp в корне или подпапке, submit freeze и постановку FIFO при валидной revision, input, назначении в `backend/src/orca_server/jobs/input_validation.py`, `backend/src/orca_server/jobs/queue.py` (FR-010–012, FR-018).
- [X] T034 [US1] Реализовать browser routes `/projects`, `/jobs`, `/jobs/{id}/draft`, `/input`, `/input/transfers/*` включая abandon, `/input/files/*`, `/submit` с Pydantic DTO/revision/conflicts и pending_transfers в `backend/src/orca_server/api/projects.py`, `backend/src/orca_server/api/jobs.py`, `backend/src/orca_server/api/input.py`; подключить к `backend/src/orca_server/main.py` (FR-007–012).
- [X] T035 [US1] Реализовать серверный reserve одной готовой попытки per Job/Computer, подготовленный снимок (пока независимый Job), queue revision, reuse existing reservation при replay, приём ordered events и authorize-launch с idempotency и остановкой до разрешения в `backend/src/orca_server/jobs/dispatch.py`, `backend/src/orca_server/jobs/attempts.py` (FR-018–019, FR-022–026, R2/R7).
- [X] T036 [US1] Реализовать базовый server-side incremental SCF/SP progress/technical completion с raw exit + normal marker, проверку SCF, finite values, evidence и fail-closed при обязательной ещё не покрытой проверке распознанного вида или неопределённой применимости (технический статус отдельно), в `backend/src/orca_server/monitoring/parser.py`, `backend/src/orca_server/monitoring/checks.py` (FR-035–039; остальные поддерживаемые классы в US5/US6).
- [X] T037 [US1] Реализовать terminal manifest / declared entries и diagnostics, проверку последнего упорядоченного inventory_complete/inventory_incomplete event и digest, отказ при неполной инвентаризации для всех исходов, проверку executed .inp hash, seal stdout/stderr, finalize только при полной надёжной инвентаризации и all durable files, результатах обязательных checks и terminal proof; атомарно outcome Job/Attempt и immutable full receipt с canonical receipt_digest; compacted 410 только после подтверждённой очистки и явного удаления Job (сценарии recovery расширить в US4) в `backend/src/orca_server/jobs/finalize.py` (FR-024–025, FR-032–037, SC-011).
- [X] T038 [US1] Реализовать agent HTTP routes poll (минимальные данные зарегистрированного компьютера), `/attempts/{id}`, accept, input-manifest/input-files, authorize-launch/events/stop, logs/status/chunks/seal, result-manifest, transfers и finalize/receipt с проверкой computer/install/attempt и статусами в `backend/src/orca_server/api/agent.py`; включить в `backend/src/orca_server/main.py` (FR-004, FR-019, FR-022–026, FR-031–033).
- [X] T039 [US1] Реализовать чтение browser `/computers` для выбора, `/jobs/{id}/attempts`, `/attempts/{id}`/files/text/logs/progress с bounded offsets, SHA, provenance, исходным/фактическим .inp и tests scope в `backend/src/orca_server/api/computers.py`, `backend/src/orca_server/api/attempts.py` (FR-006, FR-024, FR-038, FR-040).
- [X] T040 [US1] Реализовать транзакционную schema и миграции SQLite WAL/FULL, FK, local single active state, event journal и receipt durable commit по [data-model.md](data-model.md) (`AgentState.installation_id`, `AgentState.computer_id`, `AgentState.schema_version`, `AgentState.last_receipt_id`), [data-model.md](data-model.md) (`LocalAttempt.attempt_id`, `LocalAttempt.job_id`, `LocalAttempt.prepared_manifest_id`, `LocalAttempt.digest`, `LocalAttempt.local_work_root`, `LocalAttempt.execution_descriptor`, `LocalAttempt.authorization_id`, `LocalAttempt.result_manifest`, `LocalAttempt.boot_id`, `LocalAttempt.unit_name`, `LocalAttempt.state`, `LocalAttempt.launch_intent_at`, `LocalAttempt.launch_marker`, `LocalAttempt.terminal_marker`, `LocalAttempt.exit_code`, `LocalAttempt.signal`, `LocalAttempt.stop_command_id`, `LocalAttempt.next_event_seq`, `LocalAttempt.receipt_id`, `LocalAttempt.receipt_digest`, `LocalAttempt.receipt_payload`), [data-model.md](data-model.md) (`PendingEvent.attempt_id`, `PendingEvent.seq`, `PendingEvent.payload`, `PendingEvent.payload_digest`, `PendingEvent.acked_at`), [data-model.md](data-model.md) (`LocalTransfer.attempt_id`, `LocalTransfer.client_transfer_id`, `LocalTransfer.file_kind`, `LocalTransfer.relative_path`, `LocalTransfer.size`, `LocalTransfer.sha256`, `LocalTransfer.committed_offset`, `LocalTransfer.state`, `LocalTransfer.server_transfer_id`), [data-model.md](data-model.md) (`LocalLogCursor.attempt_id`, `LocalLogCursor.channel`, `LocalLogCursor.server_committed_offset`) в `agent/src/orca_agent/state.py` (FR-027–033, R8).
- [X] T041 [US1] Реализовать локальный TOML 0600, interactive configure/check/run/status с immutable installation UUID, URL/токеном, ORCA executable и выделенными ресурсами в `agent/src/orca_agent/config.py`, `agent/src/orca_agent/cli.py` (FR-004–005, R8).
- [X] T042 [US1] Реализовать агентское создание workdir, bounded downloads с Range/hash, безопасную материализацию и исполняемую копию .inp, замену поддерживаемых %pal/nprocs/!PALn/%maxcore с расчётом 0.75×budget/N, проверку неоднозначных директив и сохранение оригинала в `agent/src/orca_agent/transfers.py`, `agent/src/orca_agent/orca_input.py` (FR-022–024, FR-046, R6/R9).
- [X] T043 [US1] Реализовать runner с persisted immutable execution descriptor + authorization ID до launch intent, защищёнными pre/post helper markers отдельного service UID, execution UID без записи в metadata, fixed executable/no shell, отдельным UUID unit, считыванием stdout/stderr и isolation текущего workdir, ограниченными CPU/memory; при неизвестном процессе не relaunch; установка service accounts, защищённых каталогов/полномочий строго validated UUID, autostart и Restart=no для attempt в `agent/src/orca_agent/runner.py`, `agent/systemd/orca-agent.service`, `agent/systemd/orca-attempt@.service`, `agent/systemd/install.sh` (FR-022–024, FR-026, FR-046, R8).
- [X] T044 [US1] Реализовать HTTPS polling loop 2–5s, accept→prepare→authorize→start, отдельный control/heartbeat и upload loop, ordered event ack, устойчивые transfer IDs, надёжную полную инвентаризацию result files, запрет manifest/finalize и сохранение каталога при ошибке перечисления/чтения/хеширования/изменении обычного файла, повтор инвентаризации с новым упорядоченным inventory_complete/digest событием, log streams/seal/receipt validation и local cleanup только после SQLite receipt и проверки оставшихся файлов; closed-state commit и last_receipt_id acknowledgement лишь после завершённой очистки в `agent/src/orca_agent/protocol.py`, `agent/src/orca_agent/transfers.py` (FR-004, FR-024–026, FR-031–033, R7; все ошибки сохраняют работу и данные).
- [X] T045 [US1] Реализовать frontend для создания/списка проектов и Job, выбора компьютера, folder input с root/nested paths, SHA/chunks, Tree, CodeMirror ORCA, указания .inp, explicit save/revision, pending list с resume/abandon и submit с явным закрытием pending transfers в `frontend/src/pages/Jobs.vue`, `frontend/src/pages/JobDetail.vue`, `frontend/src/components/InputEditor.vue`, `frontend/src/composables/useFileTransfer.ts`, `frontend/src/api/jobs.ts` (FR-007–012).
- [X] T046 [US1] Реализовать первоначальный Summary/Input/Progress/Output/Files, polling логов по byte cursor, SCF серии ECharts, выбор файлов попытки и download/text, статус/ошибка/last update в `frontend/src/components/AttemptSummary.vue`, `frontend/src/components/ProgressView.vue`, `frontend/src/components/OutputView.vue`, `frontend/src/components/AttemptFiles.vue`, `frontend/src/composables/useAttemptPolling.ts`, `frontend/src/pages/JobDetail.vue` (FR-024–025, FR-038–040, FR-044).
- [X] T047 [US1] Запустить проверки с одним Linux systemd agent и test executable, реальным PostgreSQL и браузером из `tests/e2e/us1_single_calculation.spec.ts`, `backend/tests/integration/test_draft_contract.py`, `backend/tests/integration/test_attempt_contract.py`, `agent/tests/test_single_attempt.py`; проверить обычный SCF/SP smoke на установленной ORCA, SHA/receipt, неизменяемые входы и недопустимые пути (SC-003–004, базовые SC-011).

**Проверка T047 (2026-12-23)** — синтетическая сквозная проверка Playwright/PostgreSQL 17/systemd прошла с nested upload, проверкой изоляции и многокомпонентной передачей 9+ МиБ. Отдельно выполнен реальный H₂ HF/STO-3G SP на Ubuntu 26.04.1, x86_64, ORCA 6.1.1 и Open MPI 4.1.8 через серверный Job и systemd unit. Два MPI-процесса, 2 шага SCF, энергия −1.116759307204 Eh, техническое завершение и все обязательные проверки pass. Исходный .inp совпал с загруженным, выполненный содержит nprocs=2 и maxcore=384 МиБ. SHA-256 и размеры подготовленного входа и 9 результирующих файлов совпали с серверным манифестом; digest receipt пересчитан и подтверждён, acknowledgement очистки записан в PostgreSQL, systemd Result=success. Регрессия backend — 32 теста, agent — 12 тестов. Реальные логи и файлы расчёта хранятся в изолированном тестовом стенде.

**Checkpoint** — Первый вертикальный срез демонстрирует самостоятельный поддерживаемый SCF/SP расчёт от веб-черновика до загруженного результата. Полный MVP включает остальные шесть историй.

---

## Phase 4: User Story 2 - Подключение пользователей и вычислительных компьютеров (Priority: P1)

**Goal** — Общий доступ независимых пользователей, корректная идентичность и телеметрия двух конкретных Linux-агентов.

**Independent Test** — Настроить два аккаунта и два агента, один за NAT без публичного IP. Оба пользователя видят общие данные и ресурсы, неверный токен/installation/credentials отвергается. SC-001–002 и часть SC-015.

### Tests for User Story 2

> Подготовить сценарии до соответствующего поведения. Для fixture-сценариев сначала подготовить входы/эталоны, проверить ожидаемое падение и после реализации пройти те же тесты.

- [X] T048 [P] [US2] Написать contract/API тест двух разных User sessions, общих projects/jobs, неверного токена, identity/installation scope, телеметрии и отсутствия автоматического отвязания при активной попытке в `backend/tests/integration/test_shared_access_contract.py` (FR-002–006, SC-001–002, SC-015).
- [X] T049 [P] [US2] Написать agent CLI/config/telemetry тест и сценарий двух браузерных контекстов с двумя компьютерами в `agent/tests/test_registration.py`, `tests/e2e/us2_shared_access.spec.ts` (SC-001–002).

### Implementation for User Story 2

- [X] T050 [US2] Расширить registered computer poll payload и отображаемые метрики psutil CPU/RAM/disk, ORCA version, allocation, observed/last seen; локальные изменения ресурсов применяются будущим attempts с snapshot; health check/diagnostics безопасны в `agent/src/orca_agent/protocol.py`, `agent/src/orca_agent/config.py`, `agent/src/orca_agent/cli.py` (FR-004–006).
- [X] T051 [US2] Реализовать корректную telemetry persistence, online по last_seen отдельно от Job.state, rebind/disable security и active assignment summary, reconciliation_required/reason, все поля browser contract `/computers`/`{id}` в `backend/src/orca_server/auth/identity.py`, `backend/src/orca_server/api/agent.py`, `backend/src/orca_server/api/computers.py` (FR-003–006).
- [X] T052 [US2] Реализовать общий Computers list/card на PrimeVue с resource usage, status, last seen, reconciliation reason, active job и переходом в Job/очередь; polling 5s, stale feedback в `frontend/src/pages/Computers.vue`, `frontend/src/api/computers.ts`, `frontend/src/router/index.ts` (FR-006, FR-045).
- [X] T053 [US2] Проверить тесты `backend/tests/integration/test_shared_access_contract.py`, `agent/tests/test_registration.py`, `tests/e2e/us2_shared_access.spec.ts` на двух независимых Linux-агентах и двух users, включая невозможность чужого `/attempts` и отсутствия public inbound port (SC-001–002, SC-015).

**Checkpoint** — Два исследователя имеют одинаковые возможности, два individual registered компьютера независимо работают; identity/telemetry и scoping проверены. Сценарий проверяется на тестовых готовых данных без выполнения научной работы.

---

## Phase 5: User Story 3 - Управление очередями нескольких компьютеров (Priority: P1)

**Goal** — Согласованная очередь, выбор и управление несколькими расчётами, остановка по запросу.

**Independent Test** — Создать несколько jobs на двух компьютерах, reorder/move/pause/resume/cancel/stop в двух браузерах, конкурентные claim/poll/request. Проверить максимум одну попытку и сохранность очереди. SC-005.

### Tests for User Story 3

> Подготовить сценарии до соответствующего поведения. Для fixture-сценариев сначала подготовить входы/эталоны, проверить ожидаемое падение и после реализации пройти те же тесты.

- [X] T054 [P] [US3] Написать contract и транзакционные тесты Queue/order/pause, move, cancel/stop, competing polls, stale revision, race cancel/authorize/finalize и audit в `backend/tests/integration/test_queue_contract.py` (FR-018–021, FR-026, SC-005).
- [X] T055 [P] [US3] Написать Linux integration tests cancel во время prepare/authorization/running, stop command replay/cgroup stop и Playwright queue management tests в `tests/integration/test_systemd_stop.py`, `tests/e2e/us3_queue.spec.ts` (SC-005).

### Implementation for User Story 3

- [X] T056 [US3] Реализовать очередь per computer, FIFO выбор, точную перестановку waiting IDs по queue_revision, move между двумя очередями, pause/resume, конфликт и атомарную перенумерацию под advisory lock, сохранение frozen/prepared manifests в `backend/src/orca_server/jobs/queue.py`, `backend/src/orca_server/jobs/dispatch.py` (FR-018–020, FR-026).
- [X] T057 [US3] Реализовать cancel waiting с audit и активный stop_requested/command ID, idempotent request, authorize/stop race и natural completion, освобождение резерва только после terminal+receipt в `backend/src/orca_server/jobs/attempts.py`, `backend/src/orca_server/jobs/finalize.py`, `backend/src/orca_server/jobs/audit.py` (FR-021, FR-025–026, FR-032–033).
- [X] T058 [US3] Реализовать agent stop polling/delivery и durable applied command, actual cgroup stop/proof, no arbitrary command, terminal reason и оставшиеся файлы для cancelled в `agent/src/orca_agent/protocol.py`, `agent/src/orca_agent/runner.py` (FR-021, FR-046).
- [X] T059 [US3] Подключить browser queue endpoints GET/PUT order/pause, POST move/cancel с версиями, job state и подробными 409, agent `/stop` и stop_applied event в `backend/src/orca_server/api/queues.py`, `backend/src/orca_server/api/jobs.py`, `backend/src/orca_server/api/agent.py`, `backend/src/orca_server/main.py` (FR-018–021, FR-026).
- [X] T060 [US3] Реализовать PrimeVue DataTable per computer, reorder exact permutation, move и pause/resume, cancel/stop pending, отображение позиции и refreshed conflict, routes и query polling в `frontend/src/pages/Queue.vue`, `frontend/src/api/queues.ts`, `frontend/src/components/AttemptSummary.vue`, `frontend/src/router/index.ts` (FR-018–021, FR-043–044).
- [X] T061 [US3] Выполнить `backend/tests/integration/test_queue_contract.py`, `tests/integration/test_systemd_stop.py`, `tests/e2e/us3_queue.spec.ts` с двумя компьютерами, реальной DB, конкурентными запросами и проверкой единственности active attempts и cgroups (SC-005).

**Checkpoint** — Очереди устойчивы и управляемы параллельно, пауза не останавливает активный расчёт, stop подтверждён фактическим исходом и сохранением файлов.

---

## Phase 6: User Story 4 - Надёжное выполнение при сбое и повторный запуск (Priority: P1)

**Goal** — Доказать устойчивость уже реализованного receipt/журнала, восстановление после отключения сети, перезапуска app/agent/machine, частичных передач, сохраняя prepared и предыдущую историю. Добавить ручной retry и backup/restore.

**Independent Test** — Оборвать связь во время расчёта/передачи, потерять ответы, перезапустить службы или VM, проверить UUID/историю/хеши, вручную retry interrupted. Восстановить согласованный backup и выполнить безопасную миграцию. SC-009–011, SC-013, SC-016.

### Tests for User Story 4

> Подготовить сценарии до соответствующего поведения. Для fixture-сценариев сначала подготовить входы/эталоны, проверить ожидаемое падение и после реализации пройти те же тесты.

- [X] T062 [P] [US4] Написать серверные fault/contract тесты retry, commit-before-response, partial chunk/fsync/rename→DB crash, integrity mismatch, гонки mark deleting против создания ссылки, неполной инвентаризации после ошибочного расчёта (три файла, один недоступен), duplicated event/finalize, lost receipt, restore unknown local ID, persistent reconcile hold, admin CLI inspect/apply resume-known/idle rebind с expected IDs/revision, отказ unsafe apply, SC-013 в `backend/tests/integration/test_recovery_contract.py`, `backend/tests/integration/test_file_crash_recovery.py` (FR-027–034, SC-009–011, SC-013).
- [X] T063 [P] [US4] Написать agent SQLite migration/replay/recovery тесты launch-intent before/after start, изменение TOML после authorize и restart с тем же descriptor/authorization ID, marker tampering/cgroup/boot mismatch, неполной инвентаризации с дальнейшим устранением ошибки, проверки новых/изменившихся файлов перед очисткой, receive/cleanup receipt и network fault в `agent/tests/test_recovery.py` (FR-027–033, SC-009–011).
- [ ] T064 [P] [US4] Написать полноценные Linux two-agent systemd/network interruption, app restart и backup/restore/migration проверки, schedule+manual run и failure/overdue status с сохранением предыдущей копии по quickstart в `tests/integration/test_recovery_scenarios.py`, `tests/integration/test_backup_restore.py` (SC-009–011, SC-013, SC-016).

### Implementation for User Story 4

- [X] T065 [US4] Расширить state reconciliation на сервере: активный reservation переживает restart, poll конфликт unknown local attempt/last receipt/install устанавливает persisted reconciliation_required/reason и блокирует выдачу, receipt сохранён/проверен независимо от app/Job; admin CLI inspect/apply resume-known/rebind-idle с expected IDs/revision, evidence/reason/confirm/operator audit и отказом при неподтверждённом active unit в `backend/src/orca_server/admin.py`, повтор старых events/authorizations не переводит state назад; обработка recovery diagnostics в `backend/src/orca_server/jobs/dispatch.py`, `backend/src/orca_server/jobs/attempts.py`, `backend/src/orca_server/api/agent.py` (FR-026–031, R7).
- [X] T066 [US4] Реализовать ручной retry только interrupted, новая Attempt UUID/number при reserve и прежний prepared manifest без переразрешения зависимостей, archive state, requeue/reason/audit и `/jobs/{id}/retry` в `backend/src/orca_server/jobs/queue.py`, `backend/src/orca_server/jobs/attempts.py`, `backend/src/orca_server/api/jobs.py` (FR-021, FR-028–029, SC-010).
- [X] T067 [US4] Реализовать recovery/maintenance server для сверки подтверждённого префикса и .part/final blob, повторной публикации idempotent, нарушения целостности, disk-full/IO diagnostics и безопасной очистки abandoned transfers без затрагивания referenced blobs; запуск сверки при app lifespan в `backend/src/orca_server/files/storage.py`, `backend/src/orca_server/files/transfers.py`, `backend/src/orca_server/files/logs.py`, `backend/src/orca_server/files/recovery.py`, `backend/src/orca_server/main.py` (FR-030–034, R4/R11).
- [X] T068 [US4] Реализовать SQLite schema version с транзакционной migration/проверяемой локальной копией, восстановление journal и boot/unit/marker/cgroup, повторный accept/authorize из persisted descriptor/authorization ID без relaunch, защищённый outcome marker, confirmed terminal или interrupted, при неизвестном исходе резерв и diagnostics; локальный reconcile inspect и явный cursor update после operator verification, без cleanup/relaunch в `agent/src/orca_agent/cli.py` в `agent/src/orca_agent/state.py`, `agent/src/orca_agent/runner.py` (FR-027–030).
- [X] T069 [US4] Расширить протокол reconnect/backoff, durable ack offsets и full checksum, replay неподтверждённых событий/кусков, контроль при transfer, fail-safe disk-full и interrupted/result collection, удержание локального каталога и повтор полной инвентаризации при ошибке перечисления/чтения, сохранение receipt и проверка оставшихся файлов before cleanup в `agent/src/orca_agent/protocol.py`, `agent/src/orca_agent/transfers.py` (FR-027–034).
- [X] T070 [US4] Реализовать retry action, история прежней попытки, stale last seen/отдельный offline, операционные ошибки и отсутствие фиктивного успеха при потере связи в `frontend/src/components/AttemptSummary.vue`, `frontend/src/pages/JobDetail.vue`, `frontend/src/composables/useAttemptPolling.ts`, `frontend/src/api/jobs.ts` (FR-027–029, FR-034, FR-040).
- [X] T071 [US4] Создать согласованную backup/restore процедуру (quiesce app, pg_dump -Fc + файловый том, protected config/version/checksums, отдельное хранилище, isolated volumes и restore-test.env) и оперируемую проверку referenced SHA/metadata; upgrade/runbook, daily host timer (Persistent=true), ручной запуск, RPO target 24h настраиваемый, no-overlap, last verified snapshot/error/overdue status и failure preserves previous backup, recovery без удаления томов в `deploy/backup/backup.sh`, `deploy/backup/restore.sh`, `deploy/backup/orca-webui-backup.service`, `deploy/backup/orca-webui-backup.timer`, `deploy/backup/README.md`,  `deploy/restore-test.env.example`, `backend/src/orca_server/files/verify.py` (FR-030, FR-034, R11, SC-016).
- [ ] T072 [US4] Запустить `backend/tests/integration/test_recovery_contract.py`, `backend/tests/integration/test_file_crash_recovery.py`, `agent/tests/test_recovery.py`, `tests/integration/test_recovery_scenarios.py`, `tests/integration/test_backup_restore.py`; сравнить исходный/post-restore DB+file hashes, проверить scheduled/manual backup и failure/overdue status, прогнать retry/renew reserve и Linux reboot/reconnect по quickstart (SC-009–011, SC-013, SC-016).

**Checkpoint** — После штатного рестарта/сбоя связи или передачи ни одно подтверждённое состояние/данные не потеряны, одна попытка не запускается дважды; после прерывания retry сохраняет старую попытку и prepared. Согласованный backup проверен на независимом стенде.

---

## Phase 7: User Story 5 - Цепочки зависимых расчётов (Priority: P2)

**Goal** — Пользовательский граф зависимостей между проектами/компьютерами, готовность, provenance и pinning ранее подготовленных файлов; необходимые проверки цепочки NEB-TS/FREQ/IRC доступны до её завершения.

**Independent Test** — Подготовить NEB-TS → FREQ → IRC на двух компьютерах, результата ещё нет при постановке зависимости; проверить alias/hashes, ошибки/несходимость/отсутствующий файл, циклы/пути и пропуск blocked. SC-006–007, часть SC-012.

### Tests for User Story 5

> Подготовить сценарии до соответствующего поведения. Для fixture-сценариев сначала подготовить входы/эталоны, проверить ожидаемое падение и после реализации пройти те же тесты.

- [X] T073 [P] [US5] Написать browser contract/API и DB tests `/jobs/{id}/dependencies`, path target относительно main .inp, cycle (включая concurrent), collisions/prefix, queue readiness, provenance и retry prepared и проверку сервисного условия разрешения удаления источника (HTTP delete проверяется в US7) в `backend/tests/integration/test_dependencies_contract.py` (FR-013–017, FR-041, SC-006–007, SC-012).
- [X] T074 [P] [US5] Подготовить синтетические входы/ожидаемые данные цепочки и fixture chain test NEB-TS/FREQ/IRC на двух агентах, отсутствующий файл/failed/interrupted/cancelled/несходящийся источник, независимая work за blocked и Playwright draft dependency editor в `tests/integration/test_dependency_chain.py`, `tests/e2e/us5_dependencies.spec.ts` (SC-006–007).

### Implementation for User Story 5

- [X] T075 [US5] Реализовать replace полной Dependency set только в draft под transaction lock, разрешение target relative to main .inp, unique/canonical, ацикличность incl concurrent, конфликт файл/каталог, повторную проверку назначений при смене main .inp или состава входных файлов, frozen graph при submit, source label/uuid provenance и audit в `backend/src/orca_server/jobs/dependencies.py`, `backend/src/orca_server/jobs/input_validation.py` (FR-010, FR-011, FR-013–014).
- [X] T076 [US5] Реализовать dependency readiness on submit/transition/reserve, waiting/blocked reason по текущему source attempt, проверить successful sealed files, skip blocked, create immutable prepared alias references to FileBlob и provenance по source IDs/digest, pin при retry; обработать изменения dependency state и source deletion eligibility в `backend/src/orca_server/jobs/dependencies.py`, `backend/src/orca_server/jobs/dispatch.py`, `backend/src/orca_server/files/manifests.py`, `backend/src/orca_server/jobs/finalize.py` (FR-015–019, FR-029, FR-041).
- [X] T077 [US5] Добавить минимум обязательных проверок схемы цепочки NEB/NEB-TS (стадии NEB и TS, SCF/обязательная сходимость), FREQ (техническое завершение, частоты информативны), IRC (явные ошибка/несходимость). Fixture-группы ORCA 6.1 в `tests/fixtures/orca/neb/README.md`, `tests/fixtures/orca/neb/neb_ts_converged.out`, `tests/fixtures/orca/neb/neb_ts_unconverged.out`, `tests/fixtures/orca/freq/README.md`, `tests/fixtures/orca/freq/imaginary.out`, `tests/fixtures/orca/irc/README.md`, `tests/fixtures/orca/irc/complete.out`, `tests/fixtures/orca/irc/error.out` с синтетическими эталонными выходами; правила в `backend/src/orca_server/monitoring/parser.py`, `backend/src/orca_server/monitoring/checks.py` (FR-035–037, SC-006–007; остальные группы/визуализация US6).
- [X] T078 [US5] Подключить PUT dependencies endpoint, Job/input DTO с неизменяемыми refs и canonical paths, block_reason/source path, prepared manifesto/provenance для браузера и агента в `backend/src/orca_server/api/jobs.py`, `backend/src/orca_server/api/input.py`, `backend/src/orca_server/api/agent.py`, `backend/src/orca_server/api/attempts.py` (FR-013–017, FR-044).
- [X] T079 [US5] Реализовать редактор зависимостей в Input: source job cross-project, source_path/target_path aliases, validation/error, disabled after submit, показать блокировку/готовность и происхождение на странице и в очереди в `frontend/src/components/DependencyEditor.vue`, `frontend/src/components/InputEditor.vue`, `frontend/src/components/AttemptSummary.vue`, `frontend/src/pages/Queue.vue`, `frontend/src/api/jobs.ts` (FR-013–017, FR-044).
- [X] T080 [US5] Прогнать `backend/tests/integration/test_dependencies_contract.py`, `tests/integration/test_dependency_chain.py`, `tests/e2e/us5_dependencies.spec.ts`; проверить NEB-TS/FREQ/IRC на двух agents с нужными names/hashes, ошибками/циклами/relative paths/skip blocked и старым prepared после retry (SC-006–007, часть SC-012).

**Checkpoint** — Реальная цепочка из трёх заранее подготовленных работ в разных проектах/компьютерах готовится без ручного копирования. Несходимость/ошибка/отсутствие источника объяснимы и блокируют зависимый запуск, независимые работы продолжаются.

---

## Phase 8: User Story 6 - Мониторинг, сходимость и научный анализ (Priority: P2)

**Goal** — Полный поддерживаемый набор парсеров и проверок ORCA, достоверные графики, evidence и incremental progress, безопасное поведение при неизвестных данных.

**Independent Test** — Использовать fixture outputs шести групп SCF/SP, Opt/OptTS, NEB/NEB-TS, Relaxed SCAN, FREQ, IRC/other. Проверить normal exit без convergence, FREQ imaginary, разорванные строки, неизвестный total, replay/restart. SC-008.

### Tests for User Story 6

> Подготовить сценарии до соответствующего поведения. Для fixture-сценариев сначала подготовить входы/эталоны, проверить ожидаемое падение и после реализации пройти те же тесты.

- [X] T081 [US6] Подготовить эталонные синтетические/полученные с разрешения ORCA 6.1 fixtures и ожидаемые численные результаты, версии и происхождение: `tests/fixtures/orca/README.md`, `tests/fixtures/orca/expected.json`, `tests/fixtures/orca/scf/converged.out`, `tests/fixtures/orca/scf/unconverged.out`, `tests/fixtures/orca/opt/converged.out`, `tests/fixtures/orca/opt/ts_converged.out`, `tests/fixtures/orca/opt/unconverged.out`, `tests/fixtures/orca/neb/neb_converged.out`, `tests/fixtures/orca/neb/neb_ts_converged.out`, `tests/fixtures/orca/neb/neb_ts_unconverged.out`, `tests/fixtures/orca/scan/relaxed_complete.out`, `tests/fixtures/orca/scan/relaxed_partial.out`, `tests/fixtures/orca/freq/imaginary.out`, `tests/fixtures/orca/irc/complete.out`, `tests/fixtures/orca/irc/error.out`, `tests/fixtures/orca/unsupported.out` (R9/R12). Сверить с ожидаемыми стадиями/критериями из spec FR-035–039; реальные лог-файлы проверяются в финальной приёмке.
- [X] T082 [P] [US6] Подготовить эталонные fixture тесты парсинга шести групп и обязательных checks, partial lines/offset, restart после заголовка стадии и сравнение с непрерывным прогоном, unknown version распознанного Opt с not_run required и blocked, определённый тип без специализированной проверки, normal exit nonconvergence, FREQ imaginary и отсутствие total в `backend/tests/unit/test_orca_parser.py`, `backend/tests/unit/test_orca_checks.py` (FR-035–039, SC-008).
- [X] T083 [P] [US6] Написать API progress/check/log cursor контрактные тесты и Vue composable/graph state tests, Playwright progress story для обновления без reload и сохранения attempt selection в `backend/tests/integration/test_progress_contract.py`, `frontend/tests/progress.test.ts`, `tests/e2e/us6_monitoring.spec.ts` (FR-035–039, SC-008).

### Implementation for User Story 6

- [X] T084 [US6] Расширить parser типов SCF, Opt/OptTS, NEB/NEB-TS, Relaxed SCAN, FREQ, IRC/other с stage identity, iteration/point, energy, coordinates, force/barrier/frequencies, convergence criteria/value/tolerance evidence, version fallback с сохранением применимости обязательных проверок, неизвестный total; использовать реальные значения finite numbers в `backend/src/orca_server/monitoring/parser.py` (FR-036, FR-038–039).
- [X] T085 [US6] Реализовать устойчивую обработку parser_offset и MetricSample source_offset/sample_ordinal, транзакционный incremental read committed prefix, сохранение tail partial line, restart cursor resume с повторным чтением от нуля до parser_offset для восстановления контекста без публикации повторных точек (сохранять source_offset/sample_ordinal и прежний cursor), итоговый parse полного лога и дедупликация, loop в lifespan/recovery в `backend/src/orca_server/monitoring/ingest.py`, `backend/src/orca_server/files/logs.py`, `backend/src/orca_server/main.py` (FR-031, FR-035–039).
- [X] T086 [US6] Завершить обязательные проверки SCF, geometric Opt/OptTS, NEB и TS, SCAN required points/convergence, FREQ technical/imaginary info, IRC и определённый unsupported type technical+known errors; для распознанного вида required даже при unknown version/формате, not_run с reason и failed, зависимые blocked; неопределённая применимость тоже fail-closed, technical exit+normal termination отдельно, finalize использует полные checks, в `backend/src/orca_server/monitoring/checks.py`, `backend/src/orca_server/jobs/finalize.py` (FR-035–037, FR-017).
- [X] T087 [US6] Завершить GET attempts/progress/logs/summary DTO, paged cursors/committed offset, bounded text, timestamps/elapsed and supported checks в `backend/src/orca_server/api/attempts.py` (FR-035–040).
- [X] T088 [US6] Реализовать Progress ECharts серий SCF/Opt/NEB/SCAN/FREQ, выделение мнимых частот, проценты только если известен total, evidence/status checks, bounded escaped Output cursor, stale/time/attempt selection и cleanup poll на route change в `frontend/src/components/ProgressView.vue`, `frontend/src/components/OutputView.vue`, `frontend/src/components/AttemptSummary.vue`, `frontend/src/composables/useAttemptPolling.ts` (FR-035–039, FR-044).
- [X] T089 [US6] Прогнать `backend/tests/unit/test_orca_parser.py`, `backend/tests/unit/test_orca_checks.py`, `backend/tests/integration/test_progress_contract.py`, `frontend/tests/progress.test.ts`, `tests/e2e/us6_monitoring.spec.ts`, проверить поддерживаемые fixture types/real ORCA 6.1, normal exit несошедшейся оптимизации, неизвестный формат known Opt с blocking, restart в середине стадии без дублей и generic success для определённого типа без специализированной required check (SC-008, SC-007).

**Checkpoint** — Показатели и выводы проверок основаны на фактических логах, доступны во время и после работы. Ошибка/несходимость блокирует успех, технические и научные данные отображаются раздельно.

---

## Phase 9: User Story 7 - Общий обзор, навигация и сохранение истории (Priority: P3)

**Goal** — Завершённый Dashboard/Jobs/Computers и 5 вкладок с индивидуальной историей попыток, архивом и безопасным окончательным удалением.

**Independent Test** — Создать полный набор Job states/attempts, найти запись и причину блокировки из обоих браузеров, просмотреть исходные/фактические файлы отдельной попытки и скачать, архивировать/удалить по условиям; проверить pinning зависимостей и receipt после удаления. SC-014, SC-012, SC-015.

### Tests for User Story 7

> Подготовить сценарии до соответствующего поведения. Для fixture-сценариев сначала подготовить входы/эталоны, проверить ожидаемое падение и после реализации пройти те же тесты.

- [X] T090 [P] [US7] Написать browser API контрактные тесты dashboard/filters/search/pagination/details/computers/history/archive/delete, terminal/unfinished dependency guard, retained prepared/provenance, receipt availability до подтверждённой очистки, immutable digest и compacted 410 после delete+cleanup ack, reference-aware GC, concurrent reference vs deleting в `backend/tests/integration/test_history_contract.py`, `backend/tests/integration/test_delete_recovery.py` (FR-040–045, SC-012, SC-014).
- [X] T091 [P] [US7] Написать Playwright два users с fixture Jobs всех состояний, обоими компьютерами, несколькими попытками, фильтрами, пятью вкладками, download, archive/delete confirm/blocked в `tests/e2e/us7_history.spec.ts` (SC-014, SC-012, SC-015).

### Implementation for User Story 7

- [X] T092 [US7] Реализовать backend dashboard aggregates, job list all/queue/active/completed/archived с cursor/limit, project search/filter, user attribution, reason/final metrics и отдельную attempt history, computer queue link в `backend/src/orca_server/jobs/queries.py`, `backend/src/orca_server/api/projects.py`, `backend/src/orca_server/api/jobs.py`, `backend/src/orca_server/api/dashboard.py`, `backend/src/orca_server/api/computers.py`, `backend/src/orca_server/api/attempts.py`, `backend/src/orca_server/main.py` (FR-040, FR-042–045).
- [X] T093 [US7] Реализовать terminal archive/unarchive, explicit confirm и delete под graph/queue lock, no unfinished/noncancelled dependents, сохранение provenance prepared/полного receipt до delete+cleanup ack и затем минимальной ID/digest записи с 410 при GET/finalize, nullable source refs, UserAction target_uuid в `backend/src/orca_server/jobs/history.py`, `backend/src/orca_server/api/jobs.py`, `backend/src/orca_server/jobs/audit.py`, `backend/src/orca_server/api/agent.py` (FR-041, R4–R5).
- [X] T094 [US7] Реализовать reference-aware FileBlob GC deleting state под той же row lock, что создание/снятие ссылок; проверить все ссылки, commit deleting до unlink, exclude pinned prepared and ongoing transfers, eliminate explicitly abandoned staging refs, idempotent physical cleanup/restart, сохранение полного receipt после удаления Job до подтверждённой очистки, compacted record не разрешает очистку в `backend/src/orca_server/files/cleanup.py`, `backend/src/orca_server/files/recovery.py`, `backend/src/orca_server/main.py` (FR-030–034, FR-041).
- [X] T095 [US7] Реализовать Dashboard с active, counts(waiting/blocked/completed), latest results, online/resources и links, Jobs view tabs, project selector/create/search/filters/status/queue link, paginated PrimeVue DataTable и refresh в `frontend/src/pages/Dashboard.vue`, `frontend/src/pages/Jobs.vue`, `frontend/src/pages/Computers.vue`, `frontend/src/api/dashboard.ts`, `frontend/src/router/index.ts` (FR-042–045).
- [X] T096 [US7] Завершить JobDetail пять вкладок, attempt history/selection и immutable input/actual/stage/provenance mapping, text/download, archive/unarchive/explicit delete confirmation + blocked IDs, позиция/причина/stop pending в `frontend/src/pages/JobDetail.vue`, `frontend/src/components/AttemptSummary.vue`, `frontend/src/components/InputEditor.vue`, `frontend/src/components/AttemptFiles.vue`, `frontend/src/api/jobs.ts` (FR-040–041, FR-044).
- [X] T097 [US7] Прогнать `backend/tests/integration/test_history_contract.py`, `backend/tests/integration/test_delete_recovery.py`, `tests/e2e/us7_history.spec.ts` с двумя пользователями, запрещёнными path/source deletion и разрешённым delete при recoverable receipt; убедиться в сохранении history, provenance и pinned inputs (SC-012, SC-014, SC-015).

**Checkpoint** — Все представления и операции истории работают у обоих пользователей, архив и удаления соблюдают явное подтверждение; не удаляются данные, на которые опираются незавершённые/подготовленные задания.

---

## Phase 10: Polish & Cross-Cutting Concerns

**Goal** — Свести согласованные проверки и развёртывание по конституции, устранить выявленные дефекты MVP. Новые функции за пределами исходной спецификации не добавляются.

- [ ] T098 Проверить и завершить production Compose health/order, static HTML fallback, persistent volumes, Caddy public/internal TLS и secret handling, сборку и запуск из чистого тестового проекта в `Dockerfile`, `compose.yaml`, `deploy/Caddyfile`, `deploy/config.example.toml` (FR-001, SC-013, SC-016).
- [ ] T099 Прогнать проверку изоляции на Linux с установленной ORCA/MPI, запретом чтения соседних рабочих/домашних каталогов и записи/чтения защищённых маркеров/descriptor/state, узким systemd control scope и разрешённым обычным запуском; документировать и исправить по необходимости в `tests/integration/test_systemd_isolation.py`, `agent/systemd/orca-attempt@.service`, `agent/systemd/install.sh` (FR-012, FR-046, SC-015).
- [ ] T100 Проверить устойчивость на размерах > нескольких chunks, bounded memory, log page/metric cursor, polling stale/cancel, состояние после IO error, restore и migration; закрыть конкретные регрессии из `backend/tests/integration/test_file_crash_recovery.py`, `tests/integration/test_recovery_scenarios.py`, `tests/integration/test_backup_restore.py`, `frontend/tests/progress.test.ts` (SC-009–013, SC-016).
- [ ] T101 Выполнить полный quickstart SC-001–016, `pytest backend/tests`, `pytest agent/tests`, integration tests, Vitest, Playwright, frontend build, smoke ORCA 6.1/MPI и два реальных Linux-агента; записать проверенные версии, результаты, fixture происхождение и ограничения в `specs/001-orca-calculation-manager/quickstart.md`, обновить `deploy/backup/README.md` по проверенной процедуре (все FR/SC).
- [X] T102 Проверить соответствие endpoint/Pydantic OpenAPI контрактам, data model/migrations и spec/constitution, отсутствие незакрытых требований; устранить конкретные расхождения реализации с согласованными требованиями и повторить затронутые тесты, финальная проверка документов `specs/001-orca-calculation-manager/contracts/browser-api.md`, `specs/001-orca-calculation-manager/contracts/agent-api.md`, `specs/001-orca-calculation-manager/data-model.md`, `specs/001-orca-calculation-manager/quickstart.md`.

**Checkpoint** — Все 16 критериев приёмки выполнены на заявленном стенде, проверены startup, два пользователя/агента, Linux/ORCA, сохранность и восстановление. Рабочие данные сохраняются при обновлениях; релизная проверка повторяема.

---

## Dependencies & Execution Order

### Phase Dependencies

- Phase 1 (T001–T007) → Phase 2 (T008–T019). Foundation завершает общий контекст, auth, DB и bootstrap.
- Phase 3 (US1, T020–T047) → Phase 4 (US2, T048–T053) → Phase 5 (US3, T054–T061) → Phase 6 (US4, T062–T072). Это P1 этапы.
- Phase 7 (US5, T073–T080) → Phase 8 (US6, T081–T089) после P1. Граф зависимостей использует сохранённые результаты и восстановление, US6 завершает обязательные checks, начатые в US1/US5.
- Phase 9 (US7, T090–T097) зависит от предыдущих пользовательских сценариев, Phase 10 (T098–T102) зависит от всех семи.

```mermaid
flowchart TD
    Setup[Phase 1 Setup] --> Foundation[Phase 2 Foundation]
    Foundation --> US1[US1: один расчёт]
    US1 --> US2[US2: два пользователя и агента]
    US2 --> US3[US3: очереди]
    US3 --> US4[US4: восстановление и retry]
    US4 --> US5[US5: зависимости]
    US5 --> US6[US6: мониторинг]
    US6 --> US7[US7: обзор и история]
    US7 --> Polish[Phase 10: приёмка MVP]
```

### User Story Dependencies

| Story | Зависит от | Самодостаточная проверка и граница | Задачи |
| --- | --- | --- | --- |
| US1 (P1) | Foundation | Один настроенный computer, простая поддерживаемая SCF/SP, исходный/исполненный .inp, result receipt | T020–T047 |
| US2 (P1) | US1 registration, auth, shared read | Два user contexts + два registered agents, online/offline and scope | T048–T053 |
| US3 (P1) | US1 attempt/queue и US2 multi-agent | Независимые jobs, concurrent reorder/move/pause/cancel/stop | T054–T061 |
| US4 (P1) | US1 storage/receipt/agent execution, US3 lifecycle | Одна/несколько активных attempts, разрывы и restart, ручной retry, backup/restore | T062–T072 |
| US5 (P2) | US1/US3/US4 freeze, durable success, retry | Цепочка NEB-TS → FREQ → IRC, blocked/skip/reuse | T073–T080 |
| US6 (P2) | US1 raw logs, US5 первичные specialized checks | Шесть групп fixture-логов, live cursor, проверка несходимости | T081–T089 |
| US7 (P3) | US2–US6 shared data, statuses, archive/graph | Набор подготовленных Job states, поиск, history/attempts и допустимые delete | T090–T097 |

### Within Each User Story

- Готовые tests и fixtures предшествуют реализации поведения. Проверка красного/зелёного состояния привязана к текущему срезу, проверки предыдущих срезов сохраняются.
- Модели/миграции предшествуют сервисам, сервисы и проверка безопасности — соответствующим endpoint, API и локальный lifecycle — интеграции UI/agent.
- Перед закрытием checkpoint пройти независимый сценарий и затронутые regression checks. Каждый логический коммит содержит реализацию и относящиеся к ней тесты, проверяется staged diff. Общие модули (`main.py`, `models/__init__.py`, `api/agent.py`, `jobs/queue.py`, `JobDetail.vue`) изменяются последовательными коммитами.

### Parallel Opportunities

Параллельные группы имеют разные файлы. В начале группы выполнить её явные предпосылки, при интеграции дождаться всех задач. Наличие нескольких исполнителей не меняет обязательные проверки и последовательность зависимости.

| Group | Предпосылка | Задачи | Результат |
| --- | --- | --- | --- |
| Setup | Начало | T001, T002, T003, T004 | Пакеты и local config |
| Foundation tests | T007 | T008, T009 | Identity/bootstrap checks |
| US1 tests | T019 | T020, T021, T022, T023 | Browser/agent/runner/E2E tests |
| US1 schema | T020–T023, общая DB база T011–T013 | T024, T025, T026 | Независимые файлы jobs.py, storage.py, attempt.py со строковыми FK. T027 регистрирует модели после группы |
| US2 tests | T047 | T048, T049 | Shared auth/telemetry, two users/agents |
| US3 tests | T053 | T054, T055 | Queue API/concurrency, stop/E2E |
| US4 tests | T061 | T062, T063, T064 | Server fault cases, SQLite, recovery/backup |
| US5 tests | T072 | T073, T074 | Dependency graph/contract и two-agent chain |
| US6 tests | T080 и T081 (fixtures) | T082, T083 | Parser/checks, progress API и UI |
| US7 tests | T089 | T090, T091 | Archive/delete/history contract и browser scenario |

---

## Parallel Examples Per User Story

| Story | Пример независимых задач перед реализацией |
| --- | --- |
| US1 | T020 — draft API, T021 — agent API, T022 — runner, T023 — E2E. После tests T024–T026 — модели трёх файлов. |
| US2 | T048 — shared access contract, T049 — registration/telemetry/UI. |
| US3 | T054 — concurrency API, T055 — Linux stop/browser queue. |
| US4 | T062 — server recovery/IO, T063 — SQLite/agent, T064 — restart/backup restore. |
| US5 | T073 — graph API с реальной DB, T074 — цепочка и dependency UI. |
| US6 | T081 — fixtures последовательно, затем T082 — парсер/проверки, T083 — progress API/UI. |
| US7 | T090 — history/delete safety contract, T091 — two-user browser story. |

---

## Requirements Traceability

| Requirement | Implementing tasks | Acceptance target |
| --- | --- | --- |
| FR-001 | T005, T016, T018 | SC-002, SC-013 |
| FR-002 | T010, T014, T015, T018 | SC-001, SC-015 |
| FR-003 | T010, T014, T015, T018, T051 | SC-002, SC-015 |
| FR-004 | T038, T041, T044, T050, T051 | SC-002, SC-009 |
| FR-005 | T041, T050, T051 | SC-002, SC-004 |
| FR-006 | T039, T050, T051, T052 | SC-002, SC-014 |
| FR-007 | T032, T034, T045 | SC-003, SC-014 |
| FR-008 | T032, T034, T045 | SC-001, SC-003, SC-014 |
| FR-009 | T030, T032, T034, T045 | SC-003 |
| FR-010 | T030, T033, T034, T045, T075 | SC-003, SC-012 |
| FR-011 | T030, T031, T033, T034, T045, T075 | SC-003, SC-005 |
| FR-012 | T017, T029, T031, T033, T034, T045 | SC-012, SC-015 |
| FR-013 | T075, T078, T079 | SC-006 |
| FR-014 | T075, T078, T079 | SC-006, SC-012 |
| FR-015 | T076, T078, T079 | SC-006–007 |
| FR-016 | T031, T076, T078, T079 | SC-006, SC-010 |
| FR-017 | T076, T078, T079, T086 | SC-007 |
| FR-018 | T033, T035, T056, T059, T060, T076 | SC-005, SC-013 |
| FR-019 | T035, T038, T056, T059, T060, T076 | SC-005, SC-007 |
| FR-020 | T056, T059, T060 | SC-005 |
| FR-021 | T057, T058, T059, T060, T066 | SC-005, SC-010 |
| FR-022 | T035, T038, T042, T043 | SC-004 |
| FR-023 | T035, T038, T042, T043 | SC-004 |
| FR-024 | T035, T037, T038, T039, T042, T043, T044, T046 | SC-004, SC-008 |
| FR-025 | T035, T037, T038, T044, T046, T057 | SC-005, SC-009, SC-014 |
| FR-026 | T035, T038, T043, T044, T056, T057, T059, T065 | SC-005, SC-009 |
| FR-027 | T040, T065, T068, T069, T070 | SC-009 |
| FR-028 | T040, T065, T066, T068, T069, T070 | SC-010, SC-013 |
| FR-029 | T040, T065, T066, T068, T069, T070, T076 | SC-010 |
| FR-030 | T040, T065, T067, T068, T069, T071, T094 | SC-013, SC-016 |
| FR-031 | T029, T030, T038, T040, T044, T065, T067, T069, T085, T094 | SC-009, SC-011 |
| FR-032 | T029, T030, T037, T038, T040, T044, T057, T067, T069, T094 | SC-011 |
| FR-033 | T029, T030, T037, T038, T040, T044, T057, T067, T069, T094 | SC-011 |
| FR-034 | T029, T037, T067, T069, T070, T071, T094 | SC-016 |
| FR-035 | T036, T037, T077, T085, T086, T087, T088 | SC-008 |
| FR-036 | T036, T037, T077, T084, T085, T086, T087, T088 | SC-008 |
| FR-037 | T036, T037, T077, T085, T086, T087, T088 | SC-007–008 |
| FR-038 | T036, T039, T046, T084, T085, T087, T088 | SC-004, SC-008 |
| FR-039 | T036, T046, T084, T085, T087, T088 | SC-008 |
| FR-040 | T031, T039, T046, T070, T087, T092, T096 | SC-004, SC-011, SC-014 |
| FR-041 | T076, T093, T094, T096 | SC-012, SC-014 |
| FR-042 | T092, T095 | SC-014 |
| FR-043 | T060, T092, T095 | SC-005, SC-014 |
| FR-044 | T046, T060, T078, T079, T088, T092, T095, T096 | SC-014 |
| FR-045 | T052, T092, T095 | SC-002, SC-014 |
| FR-046 | T042, T043, T058 | SC-015 |

Совокупность итоговых проверок — T098–T102 и таблица SC-001–016 в [quickstart.md](quickstart.md). Для сложных участков обязательны действительные ограничения PostgreSQL и Linux/systemd, по которым тестовый заменитель ORCA обеспечивает воспроизводимые события, а реальная ORCA проверяет поддерживаемость научного формата.

---

## Implementation Strategy

### MVP First (User Story 1 vertical slice)

1. Завершить T001–T019 и проверить фундамент.
2. Завершить T020–T047, запустить самостоятельный SCF/SP расчёт на одном компьютере и показать работоспособность вертикального среза (SC-003–004 при независимом Job).
3. Применить критерии checkpoint, исправить реальные дефекты и сохранить проверенные коммиты. Переходить к остальным обязательным сценариям.

### Incremental Delivery

1. Подключить второго пользователя/агента и управление очередями (US2–US3).
2. Пройти восстановление после сбоев и backup/restore (US4).
3. Добавить цепочки зависимостей и мониторинг (US5–US6).
4. Завершить обзор, историю, архив и безопасное удаление (US7), затем полный SC-001–016 (Phase 10).

Полный объём MVP определён исходной спецификацией. Завершение первого среза — промежуточная точка проверки исполнения, а выпуск требует всех семи историй и финальной приёмки.

### Parallel Team Strategy

После завершения prerequisite каждой параллельной группы можно распределить тесты по разным исполнителям. Реализацию общих модулей очереди/состояний/передачи, schema registry и Vue pages выполнять согласованными последовательными изменениями. Перед переходом к следующей истории включить её тесты в одну или несколько небольших работающих ревью-коммитов.

---

## Notes

- Задачи помечаются выполненными после реализации и прохождения релевантных проверок. Для недоступного реального ORCA/Linux/двухузлового стенда фиксируется конкретная непройденная проверка и причина, без автоматической отметки о прохождении.
- Сохранность данных, идемпотентность и изоляция являются частью функциональности с первого вертикального среза. Поздние истории расширяют сценарии и глубину проверок.
- При окончательном удалении Job проверяется граф и сохраняются необходимые ссылки prepared/provenance и receipt; при очистке агента требуется durable receipt.
- Версии, фактический запуск и результаты записываются при приёмке. Условия конституции проверяются на каждом коммите.
