# ScanBite

ScanBite — Android-приложение для анализа состава пищевых продуктов. Оно ищет товар по штрихкоду в Open Food Facts или распознаёт текст этикетки по фото, показывает пищевые добавки и предупреждает о выбранных пользователем аллергенах.

## Что понадобится

- Python 3.13 для сервера.
- Android Studio с Android SDK API 37 для сборки. Gradle Wrapper использует Gradle 9.6.0, проект запрашивает JDK 25 для Gradle.
- Эмулятор Android или телефон с Android 7.0 (API 24) и новее.
- Интернет для установки зависимостей, первой загрузки моделей PaddleOCR и запросов к Open Food Facts.

## 1. Запуск сервера

Откройте корень проекта в терминале macOS или Linux. Создайте виртуальное окружение и подготовьте SQLite из справочника, включённого в репозиторий.

```bash
python3.13 -m venv .venv &&
.venv/bin/python -m pip install -r backend/requirements.txt &&
.venv/bin/python -B -m backend.scripts.import_reference_data \
  --manifest backend/data/off-label-subset/manifest.json \
  --db backend/data/scanbite.sqlite3
```

Запустите сервер и оставьте терминал открытым.

```bash
SCANBITE_DB_PATH="$PWD/backend/data/scanbite.sqlite3" \
  .venv/bin/python -B -m uvicorn backend.app.main:app \
  --host 0.0.0.0 --port 8001 --access-log
```

Проверьте запуск во втором терминале командой `curl -fsS http://127.0.0.1:8001/health`. Сервер должен вернуть JSON. Включённый справочник содержит ограниченную выборку добавок для демонстрации. Порядок импорта других справочников описан в [документации базы](backend/data/README.md).

## 2. Сборка и установка APK

Откройте корень проекта в Android Studio и выполните Gradle Sync. Затем соберите APK из корня проекта.

```bash
./gradlew :app:assembleDebug "-PscanApiBaseUrl=http://10.0.2.2:8001/"
```

Адрес `10.0.2.2` подходит для стандартного эмулятора Android. Для телефона подключите его и компьютер к одной Wi-Fi сети, замените `10.0.2.2` в команде на локальный IP компьютера и пересоберите APK. Перед установкой проверьте с телефона, что открывается `http://IP_КОМПЬЮТЕРА:8001/health`.

Готовый APK находится в `app/build/outputs/apk/debug/app-debug.apk`. Чтобы установить его на подключённое устройство или запущенный эмулятор, выполните:

```bash
adb install -r app/build/outputs/apk/debug/app-debug.apk
```

На macOS можно открыть папку с APK командой `open -R app/build/outputs/apk/debug/app-debug.apk`.

## 3. Проверка первого сканирования

1. Откройте ScanBite на телефоне или эмуляторе.
2. Загрузите из галереи [контрольное фото этикетки «Доширак со вкусом кимчи»](backend/tests/fixtures/result-analysis/doshirak-kimchi.png) и отправьте его на анализ.
3. Проверьте сводку и карточки добавок. На контрольном серверном прогоне были распознаны E536, E501(i), E412, E452(i) и E621. Если фото не читается, повторите съёмку этикетки при хорошем освещении.

Чтобы проверить тот же сценарий независимо от Android, отправьте контрольное фото напрямую на сервер из корня проекта.

```bash
curl -fsS http://127.0.0.1:8001/api/v1/scan \
  -F 'photo=@backend/tests/fixtures/result-analysis/doshirak-kimchi.png;type=image/png' \
  --form-string 'allergens=[]'
```

## Материалы курсовой

- [Отчёт](docs/coursework/Report.docx)
- [Презентация](docs/coursework/Presentation.html). Скачайте HTML-файл и откройте его в браузере.
