# Лабораторна №6 — доставка Wishlist на PaaS

## Стан виконання

Хмарні API/UI staging і production працюють; перші конвеєри пройшли staging,
схвалення Porchuk і production. Відкат, перевірка відмови staging Redis та серія
expand/contract оформлюються окремими наступними релізами.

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

Для старої локальної БД з лабораторної №5: спершу зробити резервну копію,
перевірити всі таблиці/колонки/індекси, nullable й зовнішні ключі проти моделей.
Якщо схема вже відповідає head, виконати `alembic stamp 097b917cc3f3`, потім
`alembic check`. Stamp тільки записує ревізію, не створює й не змінює таблиць.
Якщо є відмінності — спершу узгодити схему окремою міграцією; stamp навмання заборонений.
Історію виправлено для навчального baseline; у спільному production з іншою
історією таку зміну не слід застосовувати без звірки схеми та плану переходу.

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
але не скасовує клієнтського бюджету. Ліміт тарифу й фактичний pg_settings
фіксуються окремо після налаштування compute.

`scripts/provision-app-role.py` створює wishlist_app з правами DML і sequence usage;
міграції працюють власником, застосунок — окремою роллю без DDL. Новий пароль
передається через APP_DB_PASSWORD, скрипт відмовляється неявно змінювати наявний.

Ще потрібні хмарні докази: staging→approval→production з однаковими SHA,
проведений rollback, backup/restore з кількістю рядків та найновішими ID/created_at,
замір часу відновлення, відключення/повернення staging Redis та expand/contract
за кілька production-релізів з відкатом на один реліз назад.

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
Злиття C дозволене тільки після фактичного rollout B і перевірки B→A→B.
