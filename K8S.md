# Лабораторна №7 — Wishlist у Kubernetes

Маніфести й скрипти містяться в цьому репозиторії: `k8s/` і `scripts/k8s/`.
Це окреме третє середовище. Neon, Upstash та Render лабораторної №6 не використовуються.

## 1. Підняти й видалити кластер

Потрібні Docker, Python 3, kubectl, curl та близько 4 ГБ пам'яті Docker.
Порт 8080 має бути вільним. На Mac перед запуском зупиніть старий UI Compose, якщо він займає цей порт.

```bash
cd /Users/mac/Documents/DevOps/lab-04/withlist-api
scripts/k8s/up.sh
```

Це одна команда: встановлює відсутній k3d з перевіркою SHA256, створює server + 2 agents,
генерує Secret, запускає PostgreSQL/Redis, виконує міграцію Job, застосовує `kubectl apply -k k8s/base`,
чекає readiness, перевіряє Ingress та встановлює Argo CD Core.
У CI `WITH_GITOPS=0`: перевіряється застосунок без необов’язкового GitOps-контролера. k3d 5.9.0, k3s `v1.33.6-k3s1`, усі образи закріплені.
Кластер має власний kubeconfig; глобальний поточний context не змінюється.

```bash
export KUBECONFIG="$PWD/.local/k8s/kubeconfig"
kubectl get nodes -o wide
kubectl -n wishlist get pods,svc,ingress,pvc
```

Відкрити `http://wishlist.localhost:8080`, API — `http://api.wishlist.localhost:8080`.
Якщо браузер не резолвить `*.localhost`, додати в `/etc/hosts`:
`127.0.0.1 wishlist.localhost api.wishlist.localhost`. Скрипт smoke використовує `curl --resolve`.

```bash
scripts/k8s/down.sh
```

**down видаляє весь навчальний кластер та його локальні дані PostgreSQL.** Приватний файл
паролів залишається, щоб повторний up був відтворюваним. Час першого холодного запуску —
743 с, включно із завантаженням образів; повторне видалення та створення з нуля разом із Argo Core — **136 с**.
Доказ: `recreate-time.json` і `recreate.txt`; це результат цього Mac і мережі, не гарантований час.
Доказ трьох нод: `docs/k8s-assets/nodes.txt`.

## 2. Дані та Secret

PostgreSQL `18.1-bookworm`: основна версія 18, як у Neon лабораторної №6.
StatefulSet `postgres`, headless Service `postgres`, PVC `data-postgres-0`, StorageClass `local-path`.
Redis `7.4.2-alpine` — Deployment без PVC, persistence вимкнено: це відновлюваний кеш.

`scripts/k8s/secret.py` генерує випадкові паролі та ключ JWT у `.local/k8s/credentials.json`
з правами 0600; каталог і kubeconfig не відстежуються Git. Secret надходить у kubectl через stdin,
без друку значень. Не запускайте `kubectl get secret -o yaml` під час демонстрації.
При повторному up паролі читаються з того самого приватного файлу; їх не можна довільно
перегенерувати поверх наявного PVC без узгодженої ротації паролів PostgreSQL.

API використовує роль `wishlist_app` із DML, міграції — `wishlist_owner` із DDL.
Init-скрипт PostgreSQL створює роль лише при першій ініціалізації порожнього тому.
Всередині локального кластера PostgreSQL/Redis працюють без TLS; доступ обмежує NetworkPolicy.
Це навчальний компроміс, не еквівалент TLS та захищеного зберігання secrets у production.

Після створення wishlist через API видалено `postgres-0`. Файли `postgres-before.txt`
та `postgres-after.txt` однакові — запис залишився. Під час цього тесту були HTTP 503,
оскільки це одна копія PostgreSQL і readiness прибирає API з endpoints.

```bash
kubectl get pv -o yaml
kubectl -n wishlist get pod postgres-0 -o wide
docker exec k3d-wishlist-agent-0 ls /var/lib/rancher/k3s/storage
```

Фактичний PV та його каталог зафіксовані у `persistent-volumes.yaml`: він лежить на
`k3d-wishlist-agent-0`, `/var/lib/rancher/k3s/storage/pvc-…_wishlist_data-postgres-0`.
Це каталог усередині Docker-ноди (на Mac — усередині Linux VM Docker Desktop), а не
спільне мережеве сховище. Node affinity PV не дає просто перенести його на іншу ноду.
Зупинка контейнера ноди зберігає дані; видалення всього k3d-кластера видаляє цей навчальний том.

У реальному невеликому проєкті PostgreSQL виніс би у керований сервіс із backup/PITR і HA.
Redis можна залишити в кластері, якщо це лише кеш і його втрата прийнятна; керований Redis
зменшує операційну роботу. API та UI природно залишаються stateless Deployments.

## 3. Застосунок, маршрути та ресурси

```mermaid
flowchart LR
  Browser -->|wishlist.localhost:8080| Traefik
  Browser -->|api.wishlist.localhost:8080| Traefik
  Traefik --> UI[UI Service / Deployment]
  Traefik --> API[API Service / Deployment 2–4 copies]
  API --> PG[Postgres headless Service / StatefulSet / PVC]
  API --> Redis[Redis Service / Deployment]
  Job[Migration Job] --> PG
```

Базові образи — публічні GHCR SHA-теги з лабораторної №6, тому imagePullSecret не потрібний.
Конфігурація — ConfigMap `api-config`/`ui-config`; паролі — Secret `wishlist-secrets`.
`ALLOWED_ORIGINS=http://wishlist.localhost:8080`, UI API URL — `http://api.wishlist.localhost:8080`.

- startup: HTTP `/version`, час на запуск процесу;
- liveness: HTTP `/version` без залежності від PostgreSQL і Redis;
- readiness: окремий `SELECT 1` у PostgreSQL з connect_timeout=2; Redis не перевіряється;
- наслідок: при відмові PostgreSQL API стають NotReady, але не перезапускаються через liveness;
  при відмові Redis залишаються Ready, cache_call перетворює помилку кешу на cache miss.

Readiness через exec створює коротке додаткове з'єднання та Python-процес кожні 5 с.
Це свідомий компроміс для використання незміненого образу лабораторної №6.
У великій системі краще окремий легкий readiness endpoint із обмеженим часом перевірки.

nginx UI вже підтримує runtime-конфігурацію та SPA fallback. Для третього середовища
змінили лише `VITE_API_BASE` і `PORT` у ConfigMap; JavaScript не перебудовували.
`/wishlists/1` відкривається через Ingress і повертає HTML, навіть при прямому оновленні URL.
Це підтверджує, що runtime-конфігурація не прив'язана до двох Render середовищ.

Перший замір `kubectl top pods --containers`: `resources-idle.txt`.

| Контейнер | Вимір CPU / RAM | Requests CPU / RAM | Limits CPU / RAM |
|---|---|---|---|
| API | 29–218m / 63–76 MiB, включно зі стартом | 100m / 128Mi | 500m / 256Mi |
| PostgreSQL | 38m / 34 MiB | 50m / 128Mi | 500m / 384Mi |
| Redis | 15m / 6 MiB | 20m / 32Mi | 200m / 64Mi |
| UI | 1m / 6 MiB | 20m / 32Mi | 200m / 64Mi |
| Job міграції | peak RSS 54,9 MiB; CPU 1,315 с | 100m / 128Mi | 500m / 256Mi |

Job профільовано через `resource.getrusage(RUSAGE_CHILDREN)` для фактичного процесу Alembic: `migration-resources.txt`;
коротке життя Job не гарантує потрапляння у scrape `kubectl top`.
Запас RAM API враховує readiness-процес та одночасні запити. CPU request API задає базу HPA,
а limit допускає короткі сплески. Ці цифри стосуються навчального навантаження, не sizing production.

## 4. Міграції до оновлення

`scripts/k8s/deploy.sh`: визначає SHA з kustomize → окремий Job з тим самим образом
та `python -m alembic upgrade head` → чекає Complete → лише тоді `kubectl apply -k`.
Ім'я містить SHA та час; backoffLimit=0, deadline=180 с, TTL=3600 с. Негативний контроль: образ ff5f0b2 не знає поточної ревізії lab06_contract_notes, Job впав;
`migration-failed-before.txt` і `migration-failed-after.txt` показують той самий працюючий SHA API.
Немає гонки двох
initContainer, які одночасно мігрують БД. Якщо Job Failed, скрипт завершується до зміни Deployment.

Недолік: порядок гарантує скрипт, а не одиночний ручний `kubectl apply -k`.
Під час bootstrap/deploy користуватися саме скриптом. Для GitOps еквівалент — PreSync Job:
невдала міграція зупиняє sync до оновлення API. Job використовує ту саму трансформацію образу.

## 5. CI і захищений PR

`.github/workflows/kubernetes.yml`: kubeconform strict → тимчасовий тринодовий k3d
у GitHub runner → Secret з випадковими тестовими значеннями → migration → rollout → HTTP
через Traefik: `/health`, `/wishlists`, SPA route, runtime URL. Після перевірки кластер видаляється.
Діагностика без Secret значень зберігається як artifact на 14 днів.

Контрольний зламаний `replicas` мав рядкове значення: kubeconform відхилив Deployment,
CI: https://github.com/KushOleks/withlist-api/actions/runs/48082471716.
Повний негативний лог: `docs/k8s-assets/ci-invalid-manifest.txt`.
Зелений прогін: https://github.com/KushOleks/withlist-api/actions/runs/48082701385.
`Kubernetes manifests` та `Kubernetes ingress smoke` додані до обов’язкових перевірок main;
попередні перевірки, 1 review, заборони force-push і обходу залишилися чинними.

## 6. Експлуатаційні перевірки

В окремому процесі працює HTTP probe з двома потоками та інтервалом 0,1 с:

```bash
python3 scripts/k8s/probe.py --output .local/k8s/demo-probe.jsonl
```

Ctrl+C завершує probe й записує summary із числом усіх кодів, зокрема 0 для мережевої помилки.
Сирі результати реальних перевірок — `docs/k8s-assets/*.jsonl`, підсумки — `*.summary.json`.

- **Оновлення:** maxSurge=1, maxUnavailable=0, minReadySeconds=5. Нові копії мають стати
  Ready до видалення старих. preStop=10 с дає endpoints/Traefik час прибрати pod із маршрутизації;
  після цього SIGTERM передається Uvicorn через exec, grace period=45 с.
- **Відкат:** `kubectl -n wishlist rollout undo deployment/api`. Це змінює живий Deployment,
  але не Git; для усунення drift потрібно повернути той самий SHA в kustomization і провести PR.
  Якщо Argo selfHeal увімкнений, він поверне Git-версію; перед ручним експериментом auto-sync призупиняється.
- **Под:** `kubectl -n wishlist delete pod -l component=api` видаляє всі копії, тому для
  демонстрації видаляється лише одне конкретне ім'я pod. Інша копія продовжує відповідати.
- **Без кешу:** `kubectl -n wishlist scale deployment/redis --replicas=0`, потім повернути 1.
  Збережені health із redis=unhealthy, readiness та restartCount обох API до/після.
- **Нода:** `docker stop k3d-wishlist-agent-0`, очікування не менше 360 с, потім `docker start`.
  Tolerations not-ready/unreachable зазвичай 300 с: evict не відбувається миттєво. Інша API копія
  теж втрачає readiness через недоступний PostgreSQL. На 360 с старий postgres-0 був Terminating, заміна не стала доступною до повернення ноди.
  `1/1 Running` у ранньому snapshot на вимкненій ноді — останній стан від kubelet, не доказ доступності.
  StatefulSet і local PV не утворюють HA:
  база не може просто використати дані іншої ноди. Збережені snapshots на 60 і 360 с та recovery.
- **Пам'ять:** тимчасовий limit 16Mi з request 8Mi (request не може перевищувати limit), нижчий за 63–76 MiB, спостерігати OOMKilled/CrashLoopBackOff,
  повернути 256Mi. RollingUpdate з maxUnavailable=0 може залишити старі здорові копії, коли
  нова копія з недостатнім лімітом не проходить startup; це очікуване блокування rollout.

## Підсумок фактичних HTTP-перевірок

| Перевірка | Запитів | Неуспішних | Тривалість, с |
|---|---:|---:|---:|
| PostgreSQL pod replacement | 796 | 70 | 45.09 |
| API pod deletion | 520 | 0 | 30.02 |
| Redis scale to zero | 532 | 0 | 42.11 |
| Agent with PostgreSQL stopped | 6601 | 5369 | 450.1 |
| SHA rolling update with grace | 15187 | 0 | 41.26 |
| rollout undo | 6260 | 0 | 45.34 |
| 16Mi limit / OOM control | 443 | 0 | 24.32 |
| Control without grace period | 12325 | 66 | 28.26 |
| Isolated drain with API pod on target node | 3114 | 0 | 22.32 |
| First drain / residual rollout traffic | 986 | 9 | 9.9 |

## Бонуси

### GitOps

`scripts/k8s/gitops.sh` встановлює Argo CD Core 3.6.4 із manifest URL, закріпленого на commit.
Немає публічного dashboard. Явний AppProject wishlist обмежує джерело цим репозиторієм,
призначення namespace wishlist та дозволені типи ресурсів; Core install не створює default project. Application стежить за `main:k8s/gitops`, PreSync виконує міграцію.
Після публікації образу `.github/workflows/gitops-image.yml` перевіряє його існування в GHCR
і комітом оновлює SHA в обох kustomization на окремій `gitops/api-…` гілці.
Учасник відкриває PR за посиланням із summary, проходить CI та review; після merge Argo забирає main.
Bot не обходить захист main і не схвалює власні зміни. Manifest-only коміти не створюють
нескінченний цикл нових image proposals. workflow_dispatch дозволяє запропонувати вже опублікований SHA.

Перевірений повний шлях: API CI 48100432525 опублікував sha-0b12a491…; ручний
запуск того самого proposal workflow 48101060800 перевірив образ і створив bot-коміт bfce52a4…;
PR №18 пройшов required CI та Approve Porchuk, merge aa926f5… . Argo сам забрав main,
виконав PreSync й оновив API до цього образу: gitops-synced.json, gitops-version.json.
Цей контрольний запуск мав event=workflow_dispatch; автоматична гілка workflow_run
для змін runtime налаштована, але її не видаємо за окремо проведений runtime-release тест.

Додатково реально показано drift після undo: auto-sync тимчасово призупинено,
Git бажав 0b12a491…, а живий API повернувся на 304fbc9… . 3461 запит без помилок.
Для постійного rollback треба PR із попереднім SHA в обох kustomization.
Це був демонстраційний відкат: auto-sync відновлено, Argo повернув бажаний Git-образ 0b12a491… .
Доказ: gitops-rollback-drift.json, gitops-rollback.summary.json, gitops-resumed.json.

Кластер робить вихідне з'єднання до GitHub; GitHub не потрібно підключатися до Mac з інтернету.
HPA керує replicas: Argo ігнорує це поле та використовує RespectIgnoreDifferences.

### Коректне завершення

Контроль без lifecycle/preStop і з terminationGracePeriodSeconds=0 дав 66 HTTP 502 із 12 325 запитів.
Traefik ще мав старий endpoint, а процес уже завершився. З preStop=10 с та grace=45 с
rolling update дав 0 помилок із 15 187 запитів. Обидва сирі журнали збережені; це конкретний
вимір, а не гарантія нульових помилок за будь-якого навантаження.

### NetworkPolicy

`data-ingress`: PostgreSQL/Redis приймають TCP лише від pod із `app=wishlist` та
`component=api` або `migration` у тому самому namespace. Інші pod мають невдале TCP-з'єднання.
Це мережевий контроль, а не захист від адміністратора, який може змінити labels або policy.

### HPA

Реальний HTTP load підняв API з 2 до 4 копій (hpa-high.json, hpa-events.txt),
після завершення навантаження HPA автоматично повернувся до 2 (hpa-low.json, hpa-after.txt).
У low snapshot desiredReplicas=2, currentReplicas ще 3; pods показують дві Running і одну
Terminating — статус контролера й завершення pod оновлюються асинхронно.
CPU target=70%, min=2, max=4; request API=100m, тому ціль приблизно 70m на копію.
metrics-server вбудований у k3s. Після зняття навантаження враховується 60-секундне вікно scaleDown.

### PDB і drain

`minAvailable: 1` не дозволяє добровільно evict останню доступну API копію.
Для обслуговування обирається нода **без PostgreSQL**, інакше єдина база спричинить простій.
`kubectl drain <node> --ignore-daemonsets --delete-emptydir-data`, потім `kubectl uncordon <node>`.
Перший запуск мав 9 HTTP 502 у хвості попереднього аварійного rollout; на цільовій ноді тоді
не було API pod, тому він не зарахований як доказ API drain. Цей журнал збережений як drain-first.
Перед повторенням дочекалися стабілізації, тимчасово підняли minReplicas до 3, перевірили
наявність API pod на server-0 й виконали drain: 0 помилок із 3114 запитів. PostgreSQL,
Traefik та CoreDNS у цьому ізольованому тесті були на інших нодах. Після тесту minReplicas=2 відновлено.
PDB не гарантує доступність при раптовій відмові ноди або OOM.

## Команди для повторення перевірок

У кожному терміналі: `export KUBECONFIG="$PWD/.local/k8s/kubeconfig"`.
В окремому терміналі запустити probe; зупинити Ctrl+C після відновлення сервісу.
Усі команди нижче стосуються лише disposable k3d-wishlist, не Render.

```bash
# Під навантаженням: 8 клієнтів, інтервал 0,01 с між їх запитами.
python3 scripts/k8s/probe.py --output .local/k8s/load.jsonl --threads 8 --interval 0.01 --path /version
# В іншому терміналі:
NEW_IMAGE=ghcr.io/kusholeks/wishlist-api:sha-d91f8a115a66f808035c0f68bc5a3cbdc965d9cd
scripts/k8s/migrate.sh "$NEW_IMAGE"
kubectl -n wishlist set image deployment/api "api=$NEW_IMAGE"
kubectl -n wishlist rollout status deployment/api
kubectl -n wishlist rollout undo deployment/api
kubectl -n wishlist rollout status deployment/api

# Лише одна копія API:
kubectl -n wishlist get pods -l component=api
kubectl -n wishlist delete pod <одне-конкретне-ім’я>

# Redis outage та повернення:
kubectl -n wishlist scale deployment/redis --replicas=0
kubectl -n wishlist get pods -l component=api
kubectl -n wishlist scale deployment/redis --replicas=1

# Обов'язково не менше 6 хвилин. Під час очікування дивитися nodes/pods/events.
docker stop k3d-wishlist-agent-0
sleep 360
kubectl -n wishlist get pods -o wide
docker start k3d-wishlist-agent-0

# Валідний OOM-контроль: request теж зменшений, інакше API Kubernetes відхилить зміну.
kubectl -n wishlist set resources deployment/api --requests=cpu=100m,memory=8Mi --limits=cpu=500m,memory=16Mi
kubectl -n wishlist get pods -l component=api -o json
# Повернути requests/limits та інші параметри до Git:
kubectl apply -k k8s/base
```

Коли Argo активний, спочатку призупинити auto-sync для навчальної зміни, інакше selfHeal
поверне Git-стан. Після тесту відновити канонічну Application:

```bash
kubectl -n argocd patch application/wishlist --type=merge -p '{"spec":{"syncPolicy":{"automated":null}}}'
# ... навчальний експеримент ...
kubectl apply -f k8s/cluster/argocd-application.yaml
kubectl -n argocd annotate application/wishlist argocd.argoproj.io/refresh=hard --overwrite
```

NetworkPolicy можна повторити окремим pod; пароль йому не передається, перевіряється саме TCP:

```bash
kubectl apply -f k8s/tests/network-outsider.yaml
kubectl -n wishlist wait --for=condition=Ready pod/network-outsider --timeout=120s
kubectl -n wishlist exec network-outsider -- python -c 'import socket; socket.create_connection(("postgres",5432),timeout=2)'
kubectl -n wishlist exec network-outsider -- python -c 'import socket; socket.create_connection(("redis",6379),timeout=2)'
# Ті самі команди з deployment/api успішні.
kubectl -n wishlist delete pod network-outsider
```

Для демонстраційного входу після нового порожнього кластера:
`python3 scripts/k8s/demo.py`. Він створює користувача й wishlist через справжній Ingress API.
Пароль залишається у приватному `.local/k8s/demo.json`; у Git і CI-логи не виводиться.

## Акаунти та демонстрація

KushOleks: маніфести, локальний кластер, перевірки та PR. Porchuk: незалежне review після
перевірки diff і зеленого CI. Локальний запуск Porchuk не заявляється.
Почати захист із `scripts/k8s/up.sh`, показати nodes, namespace, workloads, UI, потім докази
збереження даних, CI та експлуатаційних перевірок. Повторювати поломку ноди наживо необов'язково:
є сирі HTTP-результати, команди, стан pod і часові зрізи.
