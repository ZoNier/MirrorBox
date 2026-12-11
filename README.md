# MirrorBox

Легкий self-hosted **read-only** вебфайловий менеджер для Linux: дозволяє переглядати каталог сервера в браузері та завантажувати файли. Без бази даних, без FTP/SMB, без запису на диск через веб.

## Можливості

- Перегляд каталогів, breadcrumbs, повернення до кореня одним кліком, рядок «..» для переходу вгору.
- Назва, тип, розмір, дата зміни; сортування за назвою, розміром і датою (каталоги завжди зверху).
- Завантаження файлів потоково (шматками по 256 KiB, без читання файлу в RAM), підтримка HTTP `Range` (докачування, перемотування медіа), `HEAD`.
- Темна тема за замовчуванням + перемикач (зберігається в браузері), українська й англійська мови (автовизначення з мови браузера).
- Працює без JavaScript для навігації та сортування; JS лише для теми, локалізації та локального формату дат.
- Жодних операцій запису: немає завантаження на сервер, видалення, перейменування, створення каталогів чи зміни прав.

## Архітектура

```
app/
├── main.py            create_app(): фабрика FastAPI, middleware безпеки, static
├── run.py             точка входу `python -m app.run` (uvicorn), код виходу 2 при помилці конфігурації
├── config.py          JSON-конфігурація + валідація Pydantic
├── logging_setup.py   логування в stderr → journald
├── models/            прості dataclass-моделі (Entry, Listing, FileInfo)
├── routes/
│   ├── browser.py     /, /download, /healthz
│   └── errors.py      обробники 400/403/404/405/416/500
├── services/
│   ├── filesystem.py  ЄДИНИЙ шар доступу до ФС + усі перевірки безпеки
│   ├── ranges.py      розбір заголовка Range
│   ├── filetypes.py   класифікація типів файлів
│   ├── formatting.py  розміри та дати
│   └── templating.py  Jinja2 + побудова URL і контексту сторінок
├── templates/         index.html, error.html (autoescape увімкнено)
└── static/            css, js, favicon
scripts/mirrorbox.service   unit-файл systemd
install.sh  update.sh  uninstall.sh
tests/
```

Обробники маршрутів — звичайні `def`, тож FastAPI виконує їх у thread pool і файлові операції не блокують event loop. Усі шляхи від клієнта проходять через `FileSystemService`.

## Вимоги

- Debian 12/13 або Armbian, systemd, root-доступ для встановлення.
- Python **3.11+** (Debian 12 — 3.11, Debian 13 — 3.13). На Armbian з Python 3.10 (напр., на базі Ubuntu 22.04) інсталятор зупиниться з поясненням.
- Залежності: `fastapi`, `uvicorn`, `pydantic`, `jinja2` (`requirements.txt`). На 32-бітних ARM (armv7) для `pydantic-core` може не бути готового wheel — тоді pip збирає його з Rust (потрібні `rustc`/`cargo`, ~хвилини).

## Встановлення

З клонованого репозиторію:

```bash
git clone https://github.com/ZoNier/MirrorBox.git
cd MirrorBox
sudo bash install.sh
```

Або без клонування: завантажте `install.sh` і запустіть — він сам завантажить архів з GitHub (`MIRRORBOX_REF=main` за замовчуванням).

Інсталятор: перевіряє root та ОС, ставить `python3-venv` тощо, створює системного користувача `mirrorbox`, розгортає лише runtime-файли у `/opt/mirrorbox` (app, scripts/mirrorbox.service, requirements.txt, VERSION, update.sh, uninstall.sh; README.md/install.sh/settings.example.json не копіюються), створює virtualenv і встановлює залежності, створює `/etc/mirrorbox/settings.json` (**існуючий не перезаписує**), створює root-каталог даних за потреби, встановлює й запускає службу та перевіряє `/healthz`. Runtime-файли та virtualenv належать `mirrorbox:mirrorbox`; конфігурація також належить цьому користувачу. Повторний запуск безпечний.

За замовчуванням служба слухає `http://127.0.0.1:8765/`, дані беруться з `/mnt/mirrorbox`.

Змінні середовища інсталятора: `MIRRORBOX_FORCE=1` (дозволити непідтримувану ОС), `MIRRORBOX_REPO`, `MIRRORBOX_REF`.

## Оновлення

```bash
sudo bash /opt/mirrorbox/update.sh            # оновити
sudo bash /opt/mirrorbox/update.sh --check    # лише перевірити наявність нової версії
sudo bash /opt/mirrorbox/update.sh --force    # перевстановити ту ж версію
sudo bash /opt/mirrorbox/update.sh --local DIR  # взяти код з локального каталогу
```

Порядок: завантаження архіву → перевірка цілісності (архів, обов'язкові файли, `VERSION`, компіляція Python) → **резервна копія** в `/var/backups/mirrorbox/` (код, unit, `pip freeze`) → підготовка нового коду поруч і швидка заміна → оновлення залежностей і unit → перезапуск → перевірка `/healthz`. Якщо нова версія не стартує, скрипт **автоматично відкочує** код, unit і залежності та повідомляє про невдачу (код виходу ≠ 0). Зберігаються три останні копії. Конфігурація, каталог даних і `git` не чіпаються; паралельні запуски блокуються через `flock`.

## Видалення

```bash
sudo bash /opt/mirrorbox/uninstall.sh                  # зберігає конфігурацію
sudo bash /opt/mirrorbox/uninstall.sh --purge-config   # + видаляє /etc/mirrorbox і резервні копії
sudo bash /opt/mirrorbox/uninstall.sh --remove-user    # + видаляє користувача mirrorbox
```

Деінсталятор видаляє службу/unit, `/opt/mirrorbox`, `/etc/mirrorbox`, резервні копії, app-specific логи/стан/кеш і системного користувача та його групу. Каталог даних (`filesystem.root_directory`, за замовчуванням `/mnt/mirrorbox`) **ніколи не видаляється**. Записи journald не можна вибірково прибрати без очищення глобального журналу; вони підпорядковуються системній політиці retention.

## Конфігурація

Файл: `/etc/mirrorbox/settings.json` (шлях можна змінити змінною `MIRRORBOX_CONFIG`). Приклад — `settings.example.json`.

| Ключ | За замовчуванням | Опис |
|---|---|---|
| `app.host` | `127.0.0.1` | Адреса прослуховування. `0.0.0.0` — лише якщо розумієте ризики (див. нижче) |
| `app.port` | `8765` | Порт (1–65535) |
| `app.log_level` | `info` | `critical`, `error`, `warning`, `info`, `debug`, `trace` |
| `app.url_prefix` | `""` | Префікс, якщо опубліковано під підшляхом, напр. `/files` |
| `filesystem.root_directory` | `/mnt/mirrorbox` | Абсолютний шлях кореня; вище за нього доступу немає |
| `filesystem.show_hidden` | `false` | Показувати файли, що починаються з `.` |
| `filesystem.follow_symlinks` | `false` | Дозволити symlink **всередині** кореня (вихід за корінь заборонений завжди) |
| `ui.default_theme` | `dark` | `dark` / `light` |
| `ui.default_language` | `auto` | `auto` / `uk` / `en` |

Відсутні ключі отримують безпечні значення, невідомі — ігноруються. Якщо файлу за *стандартним* шляхом немає — працюють defaults; якщо файл, вказаний у `MIRRORBOX_CONFIG`, відсутній або некоректний — служба завершується з кодом 2 і зрозумілим повідомленням, а systemd **не** входить у цикл перезапусків. Після зміни конфігурації: `sudo systemctl restart mirrorbox`.

### Зміна кореневого каталогу

```bash
sudo nano /etc/mirrorbox/settings.json        # "root_directory": "/srv/share"
sudo mkdir -p /srv/share
sudo chgrp -R mirrorbox /srv/share && sudo chmod -R g+rX /srv/share   # або додайте mirrorbox до потрібної групи
sudo systemctl restart mirrorbox
```

Служба працює від користувача `mirrorbox` і бачить лише те, що йому дозволено правами ОС (для диска, змонтованого з чужими правами: `sudo usermod -aG <група> mirrorbox`).

## Reverse proxy

У MirrorBox **немає автентифікації й TLS** — не відкривайте його в інтернет напряму. Залиште `127.0.0.1` і додайте проксі з паролем/SSO та HTTPS.

Nginx (піддомен, Basic Auth):

```nginx
server {
    listen 443 ssl;
    server_name files.example.com;
    # ssl_certificate ...; ssl_certificate_key ...;

    auth_basic           "MirrorBox";
    auth_basic_user_file /etc/nginx/mirrorbox.htpasswd;   # htpasswd -c ...

    location / {
        proxy_pass http://127.0.0.1:8765;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $remote_addr;
        proxy_request_buffering off;
        proxy_buffering off;          # потокова віддача великих файлів
        proxy_read_timeout 3600s;
    }
}
```

Під підшляхом (`https://example.com/files/`): у конфігурації `"url_prefix": "/files"`, а nginx має прибирати префікс:

```nginx
location /files/ {
    proxy_pass http://127.0.0.1:8765/;
    proxy_set_header Host $host;
    proxy_buffering off;
}
```

## Systemd і діагностика

```bash
systemctl status mirrorbox
journalctl -u mirrorbox -f                  # логи (stdout/stderr → journald)
curl -s http://127.0.0.1:8765/healthz       # {"status":"ok","version":"..."}
sudo systemctl restart mirrorbox
sudo -u mirrorbox MIRRORBOX_CONFIG=/etc/mirrorbox/settings.json /opt/mirrorbox/venv/bin/python -m app.run   # запуск вручну
```

| Симптом | Причина / рішення |
|---|---|
| Служба одразу завершується, код 2 | Помилка конфігурації — див. `journalctl -u mirrorbox -n 20` |
| `Address already in use` | Порт зайнятий — змініть `app.port` |
| 500 «root directory is unavailable» | Каталог `filesystem.root_directory` не існує або це не каталог |
| 403 на файлі, що існує | Немає прав у користувача `mirrorbox`, або файл — symlink при `follow_symlinks=false` |
| Порт < 1024 не відкривається | Служба працює без привілеїв; використовуйте проксі |

Unit-файл (`scripts/mirrorbox.service`): `ExecStart=/opt/mirrorbox/venv/bin/python -m app.run`, `Restart=on-failure`, `RestartPreventExitStatus=2`, обмеження перезапусків, `NoNewPrivileges`, `ProtectSystem=strict`, `ProtectHome=read-only`, `PrivateTmp`, `PrivateDevices`, порожній `CapabilityBoundingSet`, `RestrictAddressFamilies` та ін.

## Безпека та обмеження

Реалізовано: відхилення `..` та абсолютних шляхів; NUL/надто довгих шляхів; покомпонентна перевірка через `lstat`; заборона symlink за замовчуванням, а при `follow_symlinks=true` — перевірка `realpath` на вихід за корінь; повторна перевірка `(st_dev, st_ino)` відкритого файлу; `O_NOFOLLOW`; пропуск сокетів/FIFO/пристроїв; примусове `Content-Disposition: attachment` і `application/octet-stream` (HTML-файли не виконуються в браузері); autoescape у шаблонах; CSP без inline-скриптів, `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`; відсутність stack trace у відповідях; вимкнені `/docs` та `/openapi.json`; лише методи `GET`/`HEAD`.

Відомі обмеження:

- **Немає автентифікації та TLS** (див. «Reverse proxy»).
- Systemd-unit не обмежує процес лише до `root_directory` на рівні ядра (корінь налаштовується, тож шлях заздалегідь невідомий). Ізоляцію забезпечують права користувача `mirrorbox` і перевірки в самому застосунку. За потреби додайте drop-in з `TemporaryFileSystem=`/`BindReadOnlyPaths=`.
- Range: підтримується один діапазон; некоректні й множинні діапазони дають 416 (а не ігноруються); `If-Range` не підтримується.
- Дата й час у браузері показуються в локальному часовому поясі (без JS — UTC).
- Великі каталоги (десятки тисяч записів) читаються й сортуються повністю в пам'яті; пагінації немає.
- Між перевіркою шляху та відкриттям можлива гонка; вона закрита перевіркою inode, але змін самої ФС під час перегляду MirrorBox не контролює.

## Розробка і тести

```bash
python3 -m venv venv && . venv/bin/activate
pip install -r requirements-dev.txt
pytest -v                    # або: python -m unittest discover -s tests -t .
python -m app.run            # потрібен MIRRORBOX_CONFIG або /etc/mirrorbox/settings.json
```

Набір тестів: безпека шляхів і symlink, Unicode/пробіли, сортування, порожні каталоги, права доступу, Range, XSS, конфігурація, HTTP-API (TestClient), реальний запуск `python -m app.run`, синтаксис Bash, коректність systemd entrypoint. Тести, яким потрібні fastapi/pydantic/uvicorn, пропускаються (skip), якщо пакети не встановлені.

## Ліцензія

На розсуд власника репозиторію.
