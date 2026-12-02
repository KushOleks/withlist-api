# Лабораторна №6 — доставка Wishlist на PaaS

## Стан виконання

Проведено всі 6 основних завдань і 5 бонусних перевірок. API/UI розгорнуті
в staging та production; доставка, незалежні approvals, відкати, відновлення даних,
відмова Redis та триетапний expand/contract мають фактичні докази нижче.
Актуальний SHA API: `/version`; UI: `/version.json`. Підсумкова доставка main
повертає code release C після контрольного rollback C→B.

| Середовище | UI | API |
| --- | --- | --- |
| staging | https://wishlist-ui-staging-kusholeks.onrender.com | https://wishlist-api-staging-kusholeks.onrender.com |
| production | https://wishlist-ui-prod-kusholeks.onrender.com | https://wishlist-api-prod-kusholeks.onrender.com |

Початкове створення сервісів Render виконано через dashboard як bootstrap;
повторна доставка підтверджена саме GitHub-конвеєрами нижче.

## 1. Окремі сервіси даних

Neon: окремі проєкти `wishlist-staging` і `wishlist-prod`, регіон Frankfurt,
PostgreSQL 18. Застосунок використовує pooled URL з `sslmode=require`, міграції —
прямий URL з TLS. Upstash: окремі Redis-бази на Free у двох учасників команди;
з'єднання `rediss://`. Кожен Free-акаунт Upstash допускає одну базу.
Секрети не зберігаються в цьому документі, образах чи Git.

## 2. Міграції

[До виправлення](docs/deploy-assets/migrations-before.txt): початкова ревізія
`b53f680d0719` нічого не створювала; наступна падала з `UndefinedTable: users`.
Початкову ревізію виправлено явним створенням усіх чотирьох таблиць та індексів;
наступна робить `users.full_name` nullable, як у моделях.

[Після виправлення](docs/deploy-assets/migrations-after.txt): `upgrade head` з нуля
створює `users`, `wishlists`, `wish_items`, `wish_item_statuses`, `alembic_version`.
`alembic check` не виявив відмінностей від моделей. При старті API DDL немає.

```bash
# DATABASE_URL — URL застосунку; MIGRATION_DATABASE_URL — прямий URL власника схеми.
alembic upgrade head
alembic current
alembic check
```

### Перехід локальної БД лабораторної №5 без втрати даних

Старі таблиці мають відповідати **baseline 097b917cc3f3**, а не фінальному head:
чотири прикладні таблиці, `users.full_name` nullable, SQL `wishlists.description`
ще існує, `notes` ще немає. Звірити типи, nullability, defaults, індекси й FK з
першими двома міграціями. Перед діями зробити приватний pg_dump і перевірити його.
Якщо є відмінності, спершу узгодити їх окремою міграцією — stamp навмання заборонений.

Для підтвердженого baseline без alembic_version:

```bash
# Із кореня API; .env.lab05 — наявна локальна конфігурація, не cloud-секрети.
# Спершу збережіть pg_dump поза Git. Не використовуйте down -v.
docker compose --env-file .env.lab05 -f compose.yaml stop api
docker compose --env-file .env.lab05 -f compose.yaml build api
docker compose --env-file .env.lab05 -f compose.yaml run --rm --no-deps api alembic stamp 097b917cc3f3
docker compose --env-file .env.lab05 -f compose.yaml run --rm --no-deps api alembic upgrade head
docker compose --env-file .env.lab05 -f compose.yaml run --rm --no-deps api alembic check
docker compose --env-file .env.lab05 -f compose.yaml up -d --build api ui
```

Stamp тільки записує вже наявний baseline. Upgrade потім додає/backfill notes,
проводить cutover і прибирає дубль description. Старий локальний API зупиняється
до contract: він ще використовує стару колонку. Том і дані PostgreSQL зберігаються.
Якщо alembic_version уже є, спершу перевірити `alembic current`, не перезаписувати
її без аналізу. Виправлена початкова історія — навчальний baseline; для сторонньої
production-історії потрібен окремий план узгодження.

Для нової порожньої локальної БД: підняти postgres/redis, виконати `run --rm api
alembic upgrade head`, потім підняти API/UI. Застосунок більше не створює схему сам.

## 3. API

`scripts/start-api.py` через exec запускає Uvicorn на `0.0.0.0:$PORT`.
`DATABASE_URL`, `REDIS_URL`, `SECRET_KEY`, `ALLOWED_ORIGINS` різні для середовищ.
`/version` повертає commit SHA, вбудований через APP_REVISION при збірці.
Redis має таймаути; помилки кешу перетворюються на cache miss або пропущений запис.
`/health` залишається HTTP 200 з `redis=unhealthy`.
[Локальний доказ](docs/deploy-assets/local-runtime-proof.txt) також показує
HTTP 200 для `/wishlists` і нуль рестартів при недоступному Redis.

## 4. Один UI-образ

`index.html` завантажує `/runtime-config.js` перед основним JS.
`docker/15-runtime-config.sh` генерує публічну адресу API з runtime VITE_API_BASE.
Паролів у цьому файлі бути не може: його читає браузер.
Офіційний nginx entrypoint генерує конфіг із шаблону, включно з PORT;
`try_files` забезпечує SPA fallback. Runtime config має Cache-Control: no-store.

Ціна рішення: додатковий файл і залежність запуску від коректної runtime-адреси;
зміна адреси потребує перезапуску контейнера. Натомість образ і JS однакові для
staging/prod. Локально перевірено однаковий image ID, різні API origins, PORT=10000
і HTTP 200 на глибокому маршруті; тестові example.com origins не є хмарними адресами.

## 5. Доставка та відкат

`.github/workflows/deploy.yml` у кожному репозиторії очікує успішний CI main:

```text
main → lint/tests/build → GHCR sha-<40-symbol SHA>
     → staging: pull → migration (API) → deploy → wait /version → smoke
     → production: approval іншого учасника → pull того самого SHA
                  → migration (API) → deploy → verify /version і /health
```

GitHub environments: staging, production. У кожному зберігаються:

- secret `RENDER_DEPLOY_HOOK`;
- secret `MIGRATION_DATABASE_URL` тільки для API (прямий URL власника);
- variable `SERVICE_URL` — публічна HTTPS-адреса відповідного сервісу.

Repository variable `DEPLOY_ENABLED=true` вмикається після налаштування ресурсів.
Production має required reviewer Porchuk, prevent self-review та без bypass.
API й UI мають незалежні повні Git SHA. Для кожного образу staging/prod отримують
саме той SHA, який зафіксував job Resolve immutable release; перебудови між ними немає.

Міграція — окремий крок GitHub job тим самим образом перед deploy hook.
Якщо вона падає, наступні кроки й production не запускаються. Прийнятий недолік:
GitHub runner потребує прямого мережевого доступу до БД та owner-секрету;
міграції повинні бути сумісні зі старим API, який ще працює під час зміни схеми.
Конкурентні доставки одного репозиторію серіалізовані, cancel-in-progress=false.

Відкат: Actions → API delivery / UI delivery → Run workflow → main →
operation=rollback, image_sha=повний SHA попереднього придатного образу.
Після незалежного approval розгортається цей образ, крок міграції пропускається.
Downgrade схеми не виконується; сумісність попереднього коду зі схемою перевіряється до відкату.
Під час початкового налаштування не слід відкочувати на образ лабораторної №5,
який створює таблиці при старті та не містить `/version`.

## 6. Експлуатація та бонуси

Пул API обмежено DB_POOL_SIZE=3 і DB_MAX_OVERFLOW=2. Один worker × (3+2) ×
одна копія = максимум 5 клієнтських з'єднань на середовище. Staging і production
мають різні Neon-проєкти. Пулер зменшує кількість фізичних серверних сесій,
але не скасовує клієнтського бюджету. При перекритті старої й нової копій під час
rollout консервативний максимум — 2 × 5 = 10, плюс 1 direct-сесія міграції.
На момент виміру Neon показав max_connections=901; для мінімального 0,25 CU
[документація Neon](https://neon.com/docs/connect/connection-pooling) вказує 112,
із яких 7 зарезервовані: навіть бюджет 11 менший за 105 доступних. Пулер приймає
до 10 000 клієнтів, але це не 10 000 одночасних SQL-транзакцій.

`scripts/provision-app-role.py` створює wishlist_app з правами DML і sequence usage;
міграції працюють власником, застосунок — окремою роллю без DDL. Новий пароль
передається через APP_DB_PASSWORD, скрипт відмовляється неявно змінювати наявний.

### Перевірка без Redis

[Реальний хмарний журнал](docs/deploy-assets/redis-outage.json): 2 грудня 2026 року
в staging API тимчасово збережено неправильний пароль Redis. Після дозволеного
redeploy шість проб за приблизно 30 с повернули HTTP 200 для `/health` та
`/wishlists`, `redis=unhealthy`; `started_at` однаковий у всіх пробах. Додаткових
рестартів під час спостереження не було. Навмисний початковий redeploy для зміни
конфігурації не приховується і не рахується відмовою від Redis.
Правильний пароль повернуто, повторний redeploy відновив `redis=healthy` —
результат у полі recovery того самого JSON. Production під час цієї перевірки
не змінювався.

Відтворення спостережень після контрольної зміни конфігурації:

```bash
# RELEASE_SHA — потрібний повний SHA; SERVICE_URL — staging HTTPS URL.
python scripts/check-redis-outage.py
```

## Зафіксовані хмарні перевірки

- [API delivery](https://github.com/KushOleks/withlist-api/actions/runs/46735431450):
  sha-ff5f0b2843623bdb3abf0ef4ad33b53ab699621f у staging та production.
- [UI delivery](https://github.com/KushOleks/wishlist-ui/actions/runs/46735443030):
  sha-df3caf717e7d38bef21fbb3fd6716884a1051031 у staging та production.
- [CRUD](docs/deploy-assets/cloud-crud.json), [staging UI](docs/deploy-assets/staging-ui.jpg),
  [production UI](docs/deploy-assets/production-ui.jpg): реальні записи через HTTPS.
- [Ролі й TLS](docs/deploy-assets/database-roles.json): wishlist_app має DML, CREATE TABLE
  відхиляється. TLS доведено на клієнті libpq: pg_stat_ssl за пулером показує окремий
  внутрішній канал і не є доказом відсутності TLS клієнта. На момент виміру
  max_connections=901; клієнтський бюджет одного API 5, прямі міграції додають 1
  тимчасове з'єднання у власному окремому Neon-проєкті.

### Backup/restore production

[scripts/backup-restore-proof.py](scripts/backup-restore-proof.py) робить логічний
custom-format dump через direct TLS URL. PostgreSQL client/target — pinned 18.1,
сервер Neon — 18.7 (основні версії збігаються). Секрет передається через env:

```bash
# MIGRATION_DATABASE_URL уже встановлений приватно, без друку URL в термінал.
python scripts/backup-restore-proof.py
```

[Фактичний результат](docs/deploy-assets/backup-restore.json): в users, wishlists,
wish_items і wish_item_statuses по 1 рядку; найновіші id та created_at збігаються.
Відновлення зайняло 0,565 с (витяг SQL, перетворення метаданих та застосування SQL;
порожній PostgreSQL уже був готовий). Dump приватний, поза Git; тестовий контейнер
і тільки його том після порівняння видалені.

[Початкова несумісність](docs/deploy-assets/restore-compatibility.txt): локальний
upstream PostgreSQL 18.1 не прийняв pg_attver у dump Neon. Під час повтору з копії
SQL прибрано рівно 22 ALTER COLUMN SET (pg_attver=...) statements. Початковий архів
збережено; визначення прикладної схеми та дані не прибиралися. Відновлення
транзакційне, ON_ERROR_STOP=1, і порівняння результатів обов'язкове.

### Expand/contract: release A (expand)

Мета — перейменувати wishlists.description на notes без зміни JSON-контракту API.
Release A додає notes, копіює старі дані та встановлює двобічний BEFORE trigger.
API A поки використовує description; попередній образ також продовжує працювати.
Тригер синхронізує записи старого/нового коду, включно з rollback. Ціна цього рішення —
тимчасова складність тригера та додаткова колонка. Contract не виконується, доки
попередній придатний для відкату реліз ще читає стару колонку.

### Expand/contract: release B (cutover)

Python/JSON поле description тепер відображається на SQL-колонку notes.
API B не читає й не записує SQL-колонку description. Стара колонка і тригер поки
залишені: після rollback на A записи в description синхронізуються в notes.
Ревізія lab06_read_notes є no-op: фіксує окремий сумісний реліз перед contract.
Тимчасова зайва SQL-колонка description відсутня в metadata B навмисно;
alembic check на цьому перехідному кроці покаже заплановане видалення.
Contract дозволений тільки після реального розгортання B і перевірки rollback B→A.

### Expand/contract: release C (contract)

C видаляє стару SQL-колонку description та тимчасовий trigger/function.
Перед DDL перевіряється рівність description/notes в усіх рядках; розбіжність
зупиняє міграцію. lock_timeout=3s і statement_timeout=15s не дозволяють довго
блокувати запити. Уся зміна транзакційна.

Реліз B уже працює тільки з notes, тому залишається придатним після contract.
Rollback C→B не змінює схему; A та початковий образ після C відкочувати не можна.
JSON поле description збережено — UI не потребує синхронного релізу.
Цю передумову виконано: rollout B та цикл B→A→B підтверджені нижче.

## Завершений expand/contract та історія відкатів

| Реліз | SHA образу API | Розгортання | Відкат на один реліз назад |
| --- | --- | --- | --- |
| A: expand | `0de9558817ab13e4d17d5cbca2a012d2740b4632` | [run](https://github.com/KushOleks/withlist-api/actions/runs/46740372821) | [A → початковий](https://github.com/KushOleks/withlist-api/actions/runs/46741842192) |
| B: cutover | `1a0afb4437c229b36df2e84211bf78b0c23f6f34` | [run](https://github.com/KushOleks/withlist-api/actions/runs/46742809312) | [B → A](https://github.com/KushOleks/withlist-api/actions/runs/46824684336), [повернення B](https://github.com/KushOleks/withlist-api/actions/runs/46825071479) |
| C: contract | `d91f8a115a66f808035c0f68bc5a3cbdc965d9cd` | [run](https://github.com/KushOleks/withlist-api/actions/runs/46825860996) | [C → B](https://github.com/KushOleks/withlist-api/actions/runs/46826467028) |

Кожен production job схвалено Porchuk після запуску KushOleks. При rollback крок
міграції skipped — це підтверджено у [машинній історії](docs/deploy-assets/delivery-history.json),
зібраній з GitHub API та фактично надрукованих image references у логах.
[Фінальна UI-доставка](https://github.com/KushOleks/wishlist-ui/actions/runs/46826099677)
використала `60a27a41b15cfd0531daafab5e1671d4986bfc87` в обох середовищах.

Читання і створення нових записів через HTTPS перевірено для кожного стану:
[A](docs/deploy-assets/compatibility-a-forward.json),
[rollback A](docs/deploy-assets/compatibility-a-rollback.json),
[B](docs/deploy-assets/compatibility-b-forward.json),
[rollback B](docs/deploy-assets/compatibility-b-rollback.json),
[повернення B](docs/deploy-assets/compatibility-b-restored.json),
[C](docs/deploy-assets/compatibility-c-forward.json),
[rollback C](docs/deploy-assets/compatibility-c-rollback.json).
Після C→B схема залишилася lab06_contract_notes, SQL description відсутня, а
читання/запис B працюють. Перевірка виконується [скриптом](scripts/check-release-compatibility.py)
з приватними env SERVICE_URL, DEMO_EMAIL, DEMO_PASSWORD, MIGRATION_DATABASE_URL.
[Схема](docs/deploy-assets/schema-final.json) та [alembic check](docs/deploy-assets/schema-final-check.txt)
підтверджують відповідність фінальним моделям C.

### Межі доказу доступності

[Сирі проби](docs/deploy-assets/availability.jsonl) і
[підсумок](docs/deploy-assets/availability-summary.json) збережені без вилучення помилок.
У семи контрольованих інтервалах production migration/deploy/rollback є **49 проб,
усі HTTP 200** для реального wishlist. Це вибірковий моніторинг приблизно раз на 5 с,
не математична гарантія відсутності коротшого збою.
За весь журнал — 666 проб і 5 таймаутів/мережевих помилок поза цими інтервалами;
нічні паузи Mac утворили прогалини даних. Їх не зараховано як успішні перевірки.
Render Free не надає гарантії zero-downtime; тут доведена сумісність зміни схеми,
успішні сусідні rollback та спостережувана доступність під час контрольованих кроків.
Тимчасовий probe після перевірок зупинено.

## Що показати на захисті

1. Цю таблицю середовищ і відкритий UI з реальним wishlist.
2. Alembic: порожній baseline до виправлення, повна початкова міграція,
   три ревізії expand/cutover/contract і фінальний schema check.
3. Actions delivery: staging success → Porchuk approved → production,
   однаковий image SHA; потім rollback job зі skipped migration.
4. redis-outage.json: unhealthy кеш, HTTP 200, той самий started_at, потім recovery.
5. backup-restore.json: counts/latest збігаються; час і pg_attver-перетворення пояснені.
6. database.py, роль wishlist_app та бюджет 5 steady / до 11 при rollout з міграцією;
   UI runtime-config.js і nginx template як доказ одного образу.
