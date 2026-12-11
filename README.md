# MirrorBox

Легкий self-hosted **read-only вебфайловий менеджер** для Debian/Armbian. Показує в браузері дерево вибраного каталогу сервера та віддає файли потоково. MirrorBox не змінює вміст файлової системи.

## Можливості

- Перегляд каталогів, breadcrumbs, переходи на рівень вище та до кореня.
- Метадані: назва, тип, розмір, дата модифікації.
- Сортування за назвою, розміром і датою; каталоги розміщуються перед файлами.
- **Прямі URL файлів і каталогів**: `/report.pdf`, `/docs/manual.pdf`, `/docs/`.
- `robots.txt` із `Disallow: /` для прохання до пошукових роботів не індексувати ресурс (це не механізм контролю доступу).
- Потокова передача блоками 256 KiB, без завантаження всього файлу в RAM; підтримка HTTP Range, HEAD, докачування та перемотування сумісними клієнтами.
- Темна/світла тема, українська/англійська мова (автовизначення за браузером або налаштування).
- Навігація й сортування доступні без JavaScript; JS потрібен для теми, локалізації та локального форматування дат.
- Немає веб-операцій запису: upload, delete, rename, mkdir, chmod.

## Вимоги

- Debian 12/13 або Armbian із systemd.
- Python 3.11+.
- Root-доступ для встановлення, оновлення та видалення.
- На деяких 32-бітних ARM для pydantic-core може знадобитися компіляція з Rust, якщо wheel недоступний.

## Встановлення

~~~bash
git clone https://github.com/ZoNier/MirrorBox.git
cd MirrorBox
sudo bash install.sh
~~~

Інсталятор можна запускати і з окремого install.sh: він сам завантажить архів репозиторію з GitHub.

Інсталятор перевіряє ОС/systemd/Python, встановлює системні пакети, створює системного користувача й групу `mirrorbox`, розгортає runtime, створює virtualenv, встановлює залежності, створює конфігурацію лише якщо її ще немає, встановлює systemd unit, запускає службу та перевіряє `/healthz`. Наявний `settings.json` не перезаписується. Повторний запуск передбачений для repair/reinstall; недоступний virtualenv відновлюється.

### Runtime layout

~~~text
/opt/mirrorbox/
├── app/
├── requirements.txt
├── scripts/
│   └── mirrorbox.service
├── uninstall.sh
├── update.sh
├── venv/
└── VERSION

/etc/mirrorbox/
└── settings.json
~~~

README, інсталятор і settings.example.json залишаються у вихідному репозиторії, а не в runtime. Код і venv належать `mirrorbox:mirrorbox`. Служба працює без root-привілеїв.

За замовчуванням:
- URL: `http://127.0.0.1:8765/`
- опублікований каталог: `/mnt/mirrorbox`
- конфігурація: `/etc/mirrorbox/settings.json`

## Оновлення

~~~bash
sudo bash /opt/mirrorbox/update.sh
sudo bash /opt/mirrorbox/update.sh --check
sudo bash /opt/mirrorbox/update.sh --force
sudo bash /opt/mirrorbox/update.sh --local /path/to/MirrorBox
~~~

- `--check` — перевірити версію без змін.
- `--force` — повторно розгорнути навіть ту саму версію.
- `--local DIR` — використати локальний каталог джерела замість GitHub.

Update перевіряє архів, обов'язкові файли та синтаксис Python; створює резервну копію коду, unit і pip freeze у `/var/backups/mirrorbox/`; розгортає нову версію, оновлює залежності та unit, перезапускає службу й перевіряє health endpoint. Якщо нова версія не проходить перевірку, виконується автоматичний rollback. Зберігаються три останні резервні копії. Конфігурація й дані не замінюються. Паралельні оновлення блокуються.

## Видалення

~~~bash
sudo bash /opt/mirrorbox/uninstall.sh
sudo bash /opt/mirrorbox/uninstall.sh --yes
~~~

Без `--yes` потрібне підтвердження введенням `yes`. Видаляються unit/служба, `/opt/mirrorbox`, конфігурація `/etc/mirrorbox`, backups `/var/backups/mirrorbox`, специфічні runtime/log-файли та системний користувач. Група видаляється лише якщо вона не використовується іншими користувачами.

**Каталог користувацьких даних не видаляється** — ні `/mnt/mirrorbox`, ні альтернативний шлях із конфігурації. Водночас `settings.json` видаляється, тож перед uninstall збережіть його, якщо потрібен.

## Конфігурація

Файл: `/etc/mirrorbox/settings.json`. Приклад: `settings.example.json` у репозиторії.

~~~json
{
  "app": {
    "host": "127.0.0.1",
    "port": 8765,
    "log_level": "info",
    "url_prefix": ""
  },
  "filesystem": {
    "root_directory": "/mnt/mirrorbox",
    "show_hidden": false,
    "follow_symlinks": false
  },
  "ui": {
    "default_theme": "dark",
    "default_language": "auto"
  }
}
~~~

| Параметр | Допустимі значення | Default | Опис |
|---|---|---|---|
| `app.host` | IP/hostname | `127.0.0.1` | Bind-адреса. `0.0.0.0` слухає всі IPv4 інтерфейси. |
| `app.port` | 1–65535 | `8765` | HTTP-порт. |
| `app.log_level` | critical/error/warning/info/debug/trace | `info` | Рівень журналювання. |
| `app.url_prefix` | порожній або `/files` | `""` | URL-префікс для reverse proxy; proxy має знімати його перед проксуванням. |
| `filesystem.root_directory` | абсолютний шлях | `/mnt/mirrorbox` | Корінь доступної області. Вище нього URL-навігація не виходить. |
| `filesystem.show_hidden` | true/false | `false` | Показувати dot-файли/каталоги. |
| `filesystem.follow_symlinks` | true/false | `false` | Дозволити symlink, лише якщо target залишається всередині кореня. |
| `ui.default_theme` | dark/light | `dark` | Початкова тема. |
| `ui.default_language` | auto/uk/en | `auto` | Початкова мова. |

Відсутні параметри отримують defaults, невідомі поля ігноруються. Некоректний JSON або значення спричиняють exit code 2; systemd не робить нескінченний restart-loop для цього коду.

Після редагування:

~~~bash
sudo nano /etc/mirrorbox/settings.json
sudo systemctl restart mirrorbox
~~~

### Права на каталог

Щоб публікувати, наприклад, `/srv/share`, змініть `filesystem.root_directory`, створіть каталог і надайте користувачу служби права читання та проходу:

~~~bash
sudo mkdir -p /srv/share
sudo chgrp -R mirrorbox /srv/share
sudo chmod -R g+rX /srv/share
sudo systemctl restart mirrorbox
~~~

Підбирайте групи/ACL відповідно до власної політики; не застосовуйте рекурсивні chmod/chgrp до важливого дерева без перевірки. MirrorBox не обходить системні permissions.

## Прямі URL та навігація

- `/` — корінь опублікованого каталогу.
- `/readme.txt` — файл у корені.
- `/docs/manual.pdf` — файл у підкаталозі.
- `/docs/` — перегляд каталогу.
- `/docs/?sort=date&order=desc` — сортування за датою у зворотному порядку.

Старий endpoint `/download?path=relative/path` збережено для сумісності, але UI генерує прямі clean URLs.

## Reverse proxy / безпека

MirrorBox **не має вбудованої автентифікації або TLS**. Не відкривайте його напряму в інтернет. Рекомендовано localhost + reverse proxy з HTTPS та Basic Auth/SSO.

Приклад Nginx для піддомену:

~~~nginx
server {
    listen 443 ssl;
    server_name files.example.com;

    # Налаштуйте ssl_certificate та ssl_certificate_key.
    auth_basic "MirrorBox";
    auth_basic_user_file /etc/nginx/mirrorbox.htpasswd;

    location / {
        proxy_pass http://127.0.0.1:8765;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $remote_addr;
        proxy_buffering off;
        proxy_request_buffering off;
        proxy_read_timeout 3600s;
    }
}
~~~

Для `https://example.com/files/` встановіть `app.url_prefix` у `/files` і налаштуйте proxy на видалення префікса перед передачею запиту:

~~~nginx
location /files/ {
    proxy_pass http://127.0.0.1:8765/;
    proxy_set_header Host $host;
    proxy_buffering off;
}
~~~

## Systemd та діагностика

~~~bash
systemctl status mirrorbox
journalctl -u mirrorbox -f
journalctl -u mirrorbox -n 100 --no-pager
curl -s http://127.0.0.1:8765/healthz
sudo systemctl restart mirrorbox
~~~

`/healthz` повертає JSON зі статусом і версією.

Типові проблеми:
- **Exit code 2** — конфігурація невалідна; перевірте JSON та поля.
- **Address already in use** — порт зайнятий; змініть `app.port`.
- **Root directory unavailable** — configured root не існує або не є каталогом.
- **403** — сервісний користувач не має прав або symlink заборонений.
- Файл є в shell, але відсутній у UI — перевірте права `x` на кожному parent-каталозі та read на файл.

## Безпека та обмеження

- Валідація шляхів проти traversal, абсолютних шляхів, NUL і надмірної довжини.
- Symlink заборонено за замовчуванням; при дозволі перевіряється, що resolved target не виходить за configured root.
- FIFO, сокети та пристрої не віддаються.
- Файли передаються як attachment із `application/octet-stream` та `nosniff`.
- CSP та security headers; stack traces не показуються; OpenAPI/docs endpoints вимкнені.
- HTTP methods: GET і HEAD.
- Range: один byte range; некоректні або множинні діапазони повертають 416; If-Range не реалізований.
- Дати форматуються локально JavaScript; без JS дата відображається в UTC.
- Великі каталоги читаються/сортуються повністю в RAM; пагінації немає.
- Systemd hardening знижує привілеї, але не створює окремий mount namespace лише для configured root. Обмеження забезпечують Unix permissions і перевірки застосунку.

## Архітектура

~~~text
app/
├── main.py                 FastAPI factory, middleware, static
├── run.py                  uvicorn entrypoint
├── config.py               JSON + Pydantic validation
├── logging_setup.py         stderr/journald
├── models/                  dataclass models
├── routes/
│   ├── browser.py           listings, direct files, legacy download, healthz
│   └── errors.py            HTTP error handlers
├── services/
│   ├── filesystem.py        filesystem access/security
│   ├── ranges.py            HTTP Range parsing
│   ├── filetypes.py         file classification
│   ├── formatting.py        sizes/dates
│   └── templating.py        URL and listing context
├── templates/                HTML (autoescape)
└── static/                   CSS, JS, favicon
~~~

## Розробка та тести

~~~bash
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements-dev.txt
python -m unittest discover -s tests -v
python -m app.run
~~~

CI перевіряє Bash syntax, Python compilation і unittest suite. Для локального запуску створіть каталог даних і конфігурацію або задайте `MIRRORBOX_CONFIG`.

## Ліцензія

MirrorBox розповсюджується за ліцензією [MIT](LICENSE).
