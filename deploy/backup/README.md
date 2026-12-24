# Резервное копирование и восстановление

Управляющий сервер должен иметь Docker Compose, Python 3 и независимое защищённое хранилище резервных копий. Снимок содержит согласованные PostgreSQL dump, файловый том, Caddy TLS data, конфигурацию с секретами, Compose и сведения об образах. Доступ к снимкам предоставляется только администраторам. Агенты продолжают локальное исполнение во время остановки приложения, затем возобновляют передачу.

## Настройка и запуск

Создайте `/etc/orca-webui/backup.env` с правами `0600`, например:

```dotenv
ORCA_BACKUP_DIR=/mnt/independent-storage/orca-webui
ORCA_BACKUP_RPO_HOURS=24
COMPOSE_PROJECT_NAME=orca
COMPOSE_ENV_FILES=/opt/orca-webui/.env
```

Укажите фактический проект, env-файл и независимое хранилище. Вручную выполните из каталога проекта с соответствующим окружением:

```bash
./deploy/backup/backup.sh
./deploy/backup/backup.sh --status
```

Для ежедневного запуска установите `orca-webui-backup.service` и `.timer` в `/etc/systemd/system/`, при необходимости измените абсолютный путь в service. Запустите `systemctl daemon-reload` и `systemctl enable --now orca-webui-backup.timer`. Таймер использует `OnCalendar=daily` и `Persistent=true`. Ручной запуск через `systemctl start orca-webui-backup.service` использует ту же блокировку, конфигурацию и проверку. Для другого расписания задайте systemd override таймера и согласуйте RPO. `backup.sh --status` показывает последний результат, возраст снимка и возвращает ненулевой код при отсутствии успешного снимка, ошибке текущего запуска или превышении RPO. Проверка выполняется после остановки app; при ошибке app запускается обратно и предыдущая проверенная копия сохраняется. Одновременный второй запуск отклоняется.

## Восстановление после сбоя

Подготовьте обычное развёртывание с пустыми томами базы, файлов и Caddy. Если старые тома доступны, сохраните их отдельно. В `.env` задайте рабочий адрес и параметры базы из выбранного снимка. Для сборки возьмите версию приложения, соответствующую снимку. Выполните из корня проекта, подставив путь из `ORCA_CONFIG`, если он задан в `.env`:

```bash
snapshot=/mnt/independent-storage/orca-webui/snapshot-EXAMPLE
(cd "$snapshot" && sha256sum -c SHA256SUMS)
install -m 600 "$snapshot/config.toml" deploy/config.toml
docker compose build app migrate
docker compose up -d --wait db
docker compose exec -T db sh -c 'pg_restore --single-transaction --no-owner -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < "$snapshot/db.dump"
docker compose run --rm --no-deps -T --entrypoint tar app -C /var/lib/orca-server/files -xf - < "$snapshot/files.tar"
docker compose run --rm --no-deps -T --entrypoint tar proxy -C /data -xf - < "$snapshot/tls.tar"
docker compose run --rm --no-deps -T migrate
docker compose run --rm --no-deps -T --entrypoint python app -m orca_server.files.verify
```

Остановитесь при первой ошибке. Держите рабочие агенты отключёнными до сверки идентичности, резервирований и подтверждений доставки по [Agent API](../../specs/001-orca-calculation-manager/contracts/agent-api.md#operator-reconciliation-administrative-cli).

После успешной проверки запустите `docker compose up -d --wait app proxy`. Проверьте вход в WebUI, список попыток и доступность их файлов. При физической утрате носителя восстановление ограничено последним успешным снимком и локальными файлами агентов.

## Результаты проверочного восстановления

24.12.2026 процедура успешно выполнена на двух изолированных Compose-проектах с PostgreSQL 17.12 и Caddy 2.10.2. Сравнены запись Job, неизменяемый вход и его байты до и после restore. Совпали SHA-256 логического инвентаря таблиц приложения и SHA-256 списка хешей файлового тома. Сеансы входа исключены из сравнения, поскольку проверка входа создала новые сессии. Повторный restore в существующий проект отклонён. Ошибка следующего backup сохранила предыдущий проверенный снимок, статус вернул ненулевой код. Проверка просроченного снимка также вернула ненулевой код. Запуск app дожидается readiness.

Плановый запуск проверен на Ubuntu 26.04.1 с systemd 259. Временная копия штатных units была настроена на изолированный Compose-проект с `OnCalendar=*-*-* *:*:00`, `AccuracySec=1s` и `Persistent=true`. Таймер вызвал службу, которая создала новый проверенный снимок. Контрольные суммы содержимого снимка прошли сверку, а статус показал `result=success` и `overdue=false`. При повторении теста используйте интервал дольше времени одного backup, чтобы успеть проверить итоговый статус до следующего запуска. Тест `test_scheduled_backup_uses_same_verified_snapshot` проверяет срабатывание через systemd D-Bus и останавливает тестовый таймер по окончании.
