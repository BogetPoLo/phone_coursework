# ScanBite. QA Android-этапа 4

Критерии сверены с [AGENTS.md](../../AGENTS.md), [контрактом](../scan-api.md), открытыми проверками [этапа 2](android-02.md) и [этапа 3](android-03.md). Изменён только отчёт. Рабочая SQLite и настройки Ollama не менялись.

## Статус прогона и устройство

**Сквозной прогон на Android не выполнен.** На хосте найден AVD `Medium_Phone_API_37.0`, но ADB не вернул список подключённых устройств. Debug APK не собран, приложение и инструментальные тесты на устройстве не запускались. На экране устройства ничего не наблюдалось.

| Команда или условие | Ожидание | Фактический результат | Статус |
| --- | --- | --- | --- |
| `"$HOME/Library/Android/sdk/platform-tools/adb" devices -l` | Список устройств и статус `device`. | Код `1`: `ADB server didn't ACK`, `could not install *smartsocket* listener: Operation not permitted`. | не выполнено — среда запретила сокет ADB. |
| `./gradlew --offline --no-daemon :app:assembleDebug :app:assembleDebugAndroidTest -PscanApiBaseUrl=http://10.0.2.2:8001/` | Собран APK приложения и тестов. | Код `1` до сборки. `java.io.FileNotFoundException: /Users/vladislav/.gradle/wrapper/dists/gradle-9.6.0-bin/42k10rwplmzkhuboz9kdazi7s/gradle-9.6.0-bin.zip.lck (Operation not permitted)`. | не выполнено — среда запретила файл блокировки. |
| Установленный Gradle с временным `GRADLE_USER_HOME`, `:app:assembleDebug :app:connectedDebugAndroidTest`, тот же `scanApiBaseUrl` | Сборка и инструментальный прогон. | Код `1` до сборки: `Could not create service of type FileLockContentionHandler using BasicGlobalScopeServices.createFileLockContentionHandler().` Причина — `java.net.SocketException: Operation not permitted`. | не выполнено — среда запретила сокет Gradle. |
| `SCANBITE_DB_PATH="$db" .venv/bin/python -B -m uvicorn backend.app.main:app --host 127.0.0.1 --port 0` с импортированной временной SQLite | Сервер открывает свободный TCP-порт. | FastAPI завершил startup, после ошибки привязки штатно завершился. Код `3`: `[Errno 1] error while attempting to bind on address ('127.0.0.1', 0): [errno 1] operation not permitted`. | не выполнено — запуск по TCP заблокирован. |
| `curl --noproxy '*' -sS -i --connect-timeout 2 --max-time 4 http://127.0.0.1:11434/api/tags` | Для теста шаблона Ollama недоступен. | Код `7`: `curl: (7) Failed to connect to 127.0.0.1 port 11434 after 0 ms: Couldn't connect to server`. | пройдено — Ollama недоступен для прогона. |

Команда повторной попытки Gradle:

```bash
qa_home=$(mktemp -d /tmp/scanbite-android04-gradle.XXXXXX)
dist=$(find "$HOME/.gradle/wrapper/dists/gradle-9.6.0-bin" -type f -path '*/bin/gradle' -print -quit)
GRADLE_USER_HOME="$qa_home" "$dist" --offline --no-daemon :app:assembleDebug \
  :app:connectedDebugAndroidTest -PscanApiBaseUrl=http://10.0.2.2:8001/
```

По коду свойство попадает в `BuildConfig.SCAN_API_BASE_URL`, откуда `ScanClient` берёт базовый URL для `POST /api/v1/scan`. При отсутствии свойства debug использует `http://10.0.2.2:8000/`. Фактического обращения с устройства по адресу `8001` не было. [Настройка debug](../../app/build.gradle.kts) · [Клиент](../../app/src/main/java/com/example/scanbite/data/remote/ScanApi.kt)

## Выполненные проверки вне устройства

### FastAPI и реальные компоненты

В HTTP-прогоне запросы обработаны Uvicorn H11 через пару сокетов. Использованы настоящий FastAPI, SQLite с синтетическим справочником и PaddleOCR с кешированными моделями. Часть сценариев использует подмены каталога, OCR или ответа модели, как указано в тестах. [Набор HTTP-тестов](../../backend/tests/test_scan_api.py)

```bash
qa_cache=$(mktemp -d /tmp/scanbite-android04-ocr.XXXXXX)
cp -R "$HOME/.paddlex/official_models" "$qa_cache/"
PADDLE_PDX_CACHE_HOME="$qa_cache" PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK=True SCANBITE_LIVE_OCR=1 \
  .venv/bin/python -B -m unittest discover -s backend/tests -p test_scan_api.py -v
```

Ожидались успешные HTTP-тесты без пропусков. Получено `Ran 11 tests in 5.307s`, `OK`, код `0`. Статус — **пройдено**. В запросе по `3017620422003` реальный каталог остался недоступен: `200 ok / unavailable / uploaded_photo_ocr`, `summary.source=template`. Найденную карточку и отсутствие товара подтвердили с подменой Open Food Facts. Qwen не запускался.

Дополнительный прогон использовал пять синтетических снимков, описанных ниже, и настоящий OCR без кода товара. Для каждого отправлялись бинарная часть `photo` и указанное поле `allergens`. Выполненная команда контрольного прогона:

```bash
export SCANBITE_QA_DIR=/tmp/scanbite-android04-fixtures.e1Pg6L
PADDLE_PDX_CACHE_HOME="$SCANBITE_QA_DIR" PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK=True \
  PYTHONPATH="$PWD" .venv/bin/python -B "$SCANBITE_QA_DIR/verify.py"
```

| PNG и личные аллергены | Ожидание | Фактический HTTP-результат | Статус |
| --- | --- | --- | --- |
| `qa-result.png`, `[]` | Читаемый русский состав, добавки, профиль и шаблонное пояснение. | `200 ok/not_checked`, `uploaded_photo_ocr`, состав «овёс, сахар, куркумин (Е 100), Е-9999». `E100 known`, `E9999 unknown_code`, `evidence="Е-9999"`. Профиль овса `fdc_id=910001`, `basis=per_100g_ingredient`. `summary.source=template`, текст содержит «Ингредиент «овёс» содержит клетчатку и магний по данным USDA.» | пройдено |
| `qa-milk.png`, `["молоко"]` | Прямое совпадение. | `200 ok`, `contains`, «Содержит молоко», `evidence="сухое молоко"`, `summary=null`. | пройдено |
| `qa-traces.png`, `["арахис"]` | Предупреждение о следах. | `200 ok`, `may_contain`, «Возможны следы арахиса», в `evidence` полная фраза, `summary=null`. | пройдено |
| `qa-contains.png`, `["арахис"]` | OCR сохраняет слово «арахис», анализ возвращает `contains`. | `200 ok`. OCR вернул «арахiс» с латинской `i`. Анализ вернул `possible_match` с просьбой проверить упаковку, `summary=null`. | ошибка OCR — QA-ANDROID-04-01 |
| `qa-blank.png`, `[]` | Нечитаемое фото и пересъёмка. | `200 unreadable_photo/not_checked`, `next_action=retake_ingredients_photo`. | пройдено |

Первый прогон остановился на `AssertionError: 'possible_match' != 'contains'`. При повторе исходные байты `qa-contains.png` снова дали `possible_match`. Снимок `qa-milk.png` добавлен для отдельного сценария `contains`. Диагностический повтор завершился `Ran 1 test in 4.203s`, `OK`, включая пять подслучаев с проверкой фактической классификации. Это не меняет статус OCR-сценария с арахисом.

### Android-компоненты с подменами

Использован изолированный JVM-прогон из [этапа 3](android-03.md). Исходники приложения и инструментальных тестов собраны заново с временными заглушками Retrofit, DataStore, ML Kit и `BuildConfig`. `ScanViewModel` получила подменённые ответы. Настоящий Android, камера, DataStore и сетевой стек Retrofit здесь не запускались.

```bash
qa_dir=/tmp/scanbite-qa-android04.ylecjD
/bin/zsh "$qa_dir/compile.sh"
qa_cp=$(cat "$qa_dir/classpath")
java -cp "$qa_dir/check.jar:$qa_cp" org.junit.runner.JUnitCore \
  com.example.scanbite.data.remote.ScanRequestSizeTest \
  com.example.scanbite.ui.scan.ScanViewModelTest
```

Ожидалось прохождение обоих классов. Получено `OK (9 tests)`, код `0`. Статус — **пройдено**. Подтверждены порядок вызовов сканера и отправки на уровне ViewModel, сохранение ведущего нуля и отправка без кода, переход в `Retake`, одна повторная отправка того же объекта запроса при двух вызовах `retry()`, сохранение локального снимка до результата загрузки фото каталога. `ResultScreenTest`, `ScanNavigationTest` и `AllergenStoreTest` скомпилированы в этой сборке. Их выполнение — **не выполнено**, поскольку они требуют инструментального Android-прогона.

### QA-ANDROID-04-01. OCR заменяет кириллическую «и» в слове «арахис»

1. Сгенерировать `qa-contains.png` по команде ниже. Отправить его в `POST /api/v1/scan` как `photo`, с `allergens=["арахис"]` и без штрихкода, с настоящим OCR и временной SQLite.
2. Сравнить `composition.text` и `allergen_warnings`.

Ожидалось «Состав: овёс, арахис.» и `contains`. Фактически в двух прогонах получено «Состав: овёс, арахiс.» с латинской `i`, `possible_match` и «Возможное совпадение. Проверьте упаковку». **Статус — ошибка распознавания на синтетическом входе.** Предупреждение сохранилось. Отображение этого ответа на Android не проверялось.

## Продолжение в обычном локальном окружении

### Запуск сервера и установки

В Android Studio через **Device Manager** запустить `Medium_Phone_API_37.0` либо подключить телефон с включённой отладкой USB и подтвердить доступ. В терминале проекта выбрать один серийный номер из `adb devices -l`. Оставить Ollama недоступным и использовать свободный тестовый порт `8001`.

В первом терминале:

```bash
export SCANBITE_QA_DIR=$(mktemp -d /tmp/scanbite-android04-local.XXXXXX)
db="$SCANBITE_QA_DIR/reference.sqlite3"
.venv/bin/python -B -m backend.scripts.import_reference_data \
  --manifest backend/tests/fixtures/reference_data/manifest.json --db "$db"
SCANBITE_DB_PATH="$db" .venv/bin/python -B -m uvicorn backend.app.main:app \
  --host 127.0.0.1 --port 8001 --access-log
```

Во втором терминале выполнить команды ниже. Для телефона вместо `10.0.2.2` установить `host=127.0.0.1` и выполнить `adb -s "$ANDROID_SERIAL" reverse tcp:8001 tcp:8001` перед сборкой. Для эмулятора reverse не нужен.

```bash
adb devices -l
printf 'Серийный номер устройства из adb: '
read -r ANDROID_SERIAL
export ANDROID_SERIAL
host=10.0.2.2
base="http://$host:8001/"
curl --noproxy '*' -fsS http://127.0.0.1:8001/health
./gradlew :app:assembleDebug -PscanApiBaseUrl="$base"
adb -s "$ANDROID_SERIAL" install -r app/build/outputs/apk/debug/app-debug.apk
adb -s "$ANDROID_SERIAL" shell am start -n com.example.scanbite/.MainActivity
./gradlew :app:connectedDebugAndroidTest -PscanApiBaseUrl="$base" \
  -Pandroid.testInstrumentationRunnerArguments.class=com.example.scanbite.ui.result.ResultScreenTest,com.example.scanbite.ui.ScanNavigationTest,com.example.scanbite.data.preferences.AllergenStoreTest
```

Проверить, что после нажатия «Отправить» именно запущенный на `8001` сервер записал `POST /api/v1/scan`. Для доказательства привязки можно остановить только этот тестовый FastAPI, проверить сетевую ошибку и запустить ту же команду снова. После телефонного прогона убрать только тестовое перенаправление командой `adb -s "$ANDROID_SERIAL" reverse --remove tcp:8001`.

### Подготовка тестовых снимков

Команда создаёт те же синтетические входы в новом временном каталоге. Используйте его путь в командах `adb push`. Для двух сценариев со штрихкодом выберите отдельный проверочный снимок с читаемым EAN-13 `0123456789012` и кадр, где тот же код виден рядом с составом. Если используется другой EAN-13 с ведущим нулём, запишите его целиком как ожидаемое значение. Для проверки реальной упаковки используйте отдельный снимок с ручной транскрипцией.

```bash
export SCANBITE_QA_PHOTOS=$(mktemp -d /tmp/scanbite-android04-photos.XXXXXX)
.venv/bin/python -B - <<'PY'
import os
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

root = Path(os.environ["SCANBITE_QA_PHOTOS"])
font = ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial.ttf", 50)
for name, lines in {
    "qa-result": ["Состав: овёс, сахар, куркумин (Е 100), Е-9999."],
    "qa-milk": ["Состав: овёс, сухое молоко."],
    "qa-traces": ["Состав: овёс, сахар.", "Возможны следы арахиса."],
    "qa-contains": ["Состав: овёс, арахис."],
    "qa-blank": [],
}.items():
    image = Image.new("RGB", (1480, 280), "white")
    draw = ImageDraw.Draw(image)
    for index, line in enumerate(lines):
        draw.text((45, 45 + 85 * index), line, font=font, fill="black")
    image.save(root / f"{name}.png")
PY
for photo in "$SCANBITE_QA_PHOTOS"/*.png; do
  adb -s "$ANDROID_SERIAL" push "$photo" /sdcard/Download/
  adb -s "$ANDROID_SERIAL" shell am broadcast -a android.intent.action.MEDIA_SCANNER_SCAN_FILE \
    -d "file:///sdcard/Download/$(basename "$photo")"
done
```

Если системная галерея ещё не видит файлы, импортировать их через Android Studio **Device Explorer** или открыть из приложения «Файлы» и сохранить в галерею.

### Сценарии на устройстве и критерии

Все строки ниже имеют статус **не выполнено** на устройстве из-за ограничений сборки, ADB и TCP. Результаты сервера и JVM приведены отдельно выше.

| Сценарий и шаги | Что зафиксировать на устройстве |
| --- | --- |
| Камера и галерея. В каждом слоте сделать снимок и выбрать PNG. Затем отменить выбор, отказать в разрешении камеры и открыть галерею. | Фото попадают в нужные слоты, отмена сохраняет прежнее фото, отказ показывает понятное сообщение и сохраняет доступ к галерее. |
| Код на основном фото, только на дополнительном фото и без кода. Отправить три отдельных запроса. Для последнего использовать `qa-result.png`. | Сервер получил точный код с ведущим нулём в первых двух случаях. В последнем `barcode` отсутствует, `catalog_status=not_checked`. Для наблюдения кода использовать временную подмену каталога ниже. |
| Аллергены и перезапуск. Добавить «молоко» и «арахис», выполнить `adb shell am force-stop com.example.scanbite`, открыть приложение снова. Отправить `qa-milk.png` и `qa-traces.png`. | Оба аллергена сохранены. Над «Состав» видны красные плашки «Содержит молоко» и «Возможны следы арахиса» в соответствующих результатах. Пояснение скрыто. |
| Фото результата и данные. Сначала запросить карточку с доступным `image_url`, затем отправить `qa-result.png` без кода с двумя выбранными фото. Ollama недоступен. | Фото каталога после загрузки заменяет локальные превью. При отсутствии URL остаются оба снимка. Видны состав, `E100`, «Е-9999» и «Неизвестный код», профиль овса с подписью «на 100 г ингредиента», русское пояснение из `template`. |
| Пересъёмка. Отправить `qa-blank.png` с дополнительным фото. Снять основной кадр заново или выбрать `qa-result.png`. | Текст пересъёмки читаем. Редактор OCR не появляется, меняется только основное фото. |
| Повтор. Остановить свой FastAPI, отправить два фото, дождаться сетевой ошибки. Поднять тот же сервер снова и быстро нажать «Повторить отправку» дважды. | Понятное сообщение о сети и действие повтора. В журнале после запуска один новый `POST /api/v1/scan`. Оба фото остаются выбранными. |
| Навигация. С открытого результата перейти в «Аллергены» и обратно. Нажать «Назад» на результате, затем выполнить новое сканирование. | Состояние сохраняется между вкладками. «Назад» возвращает к выбранным фото, «Новое сканирование» очищает выбор. |

### Подмена каталога для детерминированного сценария фото

Если реальный Open Food Facts недоступен или не возвращает подходящую карточку, остановить только свой тестовый Uvicorn и вместо него запустить команду ниже. Использовать тот же `SCANBITE_QA_DIR` и в терминале сервера явно задать `SCANBITE_QA_CARD_HOST=10.0.2.2` для эмулятора либо `127.0.0.1` для телефона с `adb reverse`. Подмена обслуживает только контрольный штрихкод, печатает его целиком и возвращает отдельное изображение. OCR остальных снимков и анализ по SQLite остаются настоящими.

```bash
export SCANBITE_QA_CARD_HOST=10.0.2.2
SCANBITE_DB_PATH="$SCANBITE_QA_DIR/reference.sqlite3" .venv/bin/python -B - <<'PY'
import os
from pathlib import Path

import uvicorn
from fastapi.responses import FileResponse
from PIL import Image, ImageDraw
from backend.app.main import app
from backend.app.services import open_food_facts as catalog

root = Path(os.environ["SCANBITE_QA_DIR"])
image_path = root / "catalog.png"
image = Image.new("RGB", (600, 280), "#eec670")
ImageDraw.Draw(image).text((40, 40), "QA CATALOG PHOTO", fill="black")
image.save(image_path)

@app.get("/qa/catalog.png")
def qa_catalog_photo():
    return FileResponse(image_path, media_type="image/png")

original_find = catalog.find_product
def qa_find(barcode):
    print(f"QA barcode={barcode!r}", flush=True)
    if barcode != "0123456789012":
        return original_find(barcode)
    host = os.environ["SCANBITE_QA_CARD_HOST"]
    return catalog.CatalogProduct(
        barcode, "Овёс QA", f"http://{host}:8001/qa/catalog.png",
        "Состав: овёс, сахар, куркумин (Е 100), Е-9999.",
    )

catalog.find_product = qa_find
uvicorn.run(app, host="127.0.0.1", port=8001, access_log=True)
PY
```

Проверка изображения с этим запуском считается прогоном с подменой Open Food Facts. Для проверки реальной карточки повторить с обычным запуском FastAPI и доступным каталогом.

## Повторная попытка с запущенным эмулятором

Пользователь сообщил, что эмулятор запущен. SDK ADB `37.0.1` дважды завершился до получения списка устройств. Серийный номер и состояние `device` не подтверждены. Debug APK отсутствует по ожидаемому пути. Новых результатов с экрана и из журнала запросов приложения нет.

| Сценарий | Ожидаемый результат | Фактический результат и подмены | Статус |
| --- | --- | --- | --- |
| Доступ к эмулятору, сборка, установка и запуск | ADB показывает `device`. Debug APK собран с `http://10.0.2.2:8001/`, установлен и открыт. | ADB вышел с кодом `1`: `could not install *smartsocket* listener: Operation not permitted`. `assembleDebug` вышел с кодом `1`: `java.io.FileNotFoundException: /Users/vladislav/.gradle/wrapper/dists/gradle-9.6.0-bin/42k10rwplmzkhuboz9kdazi7s/gradle-9.6.0-bin.zip.lck (Operation not permitted)`. Установку и запуск не пытался выполнять без APK и доступного ADB. Подмен нет. | не выполнено |
| FastAPI на `8001` и запрос из приложения | Сервер отвечает на `/health`, нажатие «Отправить» даёт один `POST /api/v1/scan` в журнале. | Контрольный манифест успешно импортирован во временную SQLite. Uvicorn завершился с кодом `3`: `[Errno 1] error while attempting to bind on address ('127.0.0.1', 8001): [errno 1] operation not permitted`. Сервер штатно завершился, строки запроса из приложения нет. Подмен нет. | не выполнено |
| `ResultScreenTest`, `ScanNavigationTest`, `AllergenStoreTest` | Три инструментальных класса стартуют на эмуляторе. | Точный запуск с фильтром классов завершился кодом `1` на том же файле блокировки Gradle Wrapper. Тестовые ответы этих классов на эмуляторе не использовались. | не выполнено |
| Камера, галерея, отмена выбора и отказ в разрешении; оба слота фото | Снимки попадают в правильные слоты, отмена сохраняет выбранный снимок, галерея доступна после отказа камеры. | Фактических действий на эмуляторе нет. Подмен не применялось. | не выполнено |
| ML Kit на основном и дополнительном снимках и этикетка без кода | Два запроса с полным кодом с ведущим нулём и один запрос без части `barcode`. | Запросов Android нет. Серверная фикстура `qa-result.png` без кода снова дала `200 ok/not_checked` с реальным OCR. ML Kit и подмена каталога на эмуляторе не запускались. | не выполнено на эмуляторе |
| Сохранение аллергенов и красные плашки перед составом | После перезапуска список сохранён. Молоко и следы арахиса отображаются перед составом. | Перезапуск и положение плашек не наблюдались. Серверные фикстуры с реальным OCR снова дали `contains` для молока и `may_contain` для следов арахиса, обе с `summary=null`. | не выполнено на эмуляторе |
| Фото каталога, запасные снимки, состав, добавки, профиль и шаблон | Экран показывает нужные фото и данные. При недоступном Ollama показано русское пояснение из шаблона. | Экран не наблюдался. Ollama на `127.0.0.1:11434` недоступен, `curl` вернул код `7`. Повтор `qa-result.png` подтвердил `E100`, `E9999`, профиль овса на 100 г ингредиента и `summary.source=template` через FastAPI без подмены OCR или Ollama. Каталог не вызывался в запросе без кода. | не выполнено на эмуляторе |
| Пересъёмка после `qa-blank.png` | На экране доступна пересъёмка основного фото, отдельный снимок остаётся. | Реальный OCR на сервере повторно дал `200 unreadable_photo` и `retake_ingredients_photo`. Кнопка на эмуляторе не проверена. | не выполнено на эмуляторе |
| Двойное нажатие «Повторить отправку» | В журнале тестового сервера ровно один новый POST. | Нажатий и доступного TCP-журнала нет. Предыдущий JVM-результат с подменой запроса остаётся отдельной проверкой. | не выполнено на эмуляторе |
| Навигация с открытого результата между вкладками и возврат к фото | Результат сохраняется между вкладками, «Назад» возвращает к прежним снимкам. | Новых наблюдений на эмуляторе нет. Подмен не применялось. | не выполнено |

Серверные результаты в таблице получены повтором команды `verify.py` из раздела «FastAPI и реальные компоненты». Использованы настоящий PaddleOCR, временная SQLite с контрольными данными и HTTP/1.1 через локальную пару сокетов. `Ran 1 test in 5.666s`, `OK`, пять подслучаев. QA-ANDROID-04-01 воспроизвёлся: «арахiс» с латинской `i`, `possible_match`. Это серверная проверка, источник POST — Python-клиент теста.

### Точные команды для обычного Terminal macOS

В первом окне:

```bash
cd /Users/vladislav/Documents/programmingKotlin/ScanBite
qa_dir=$(mktemp -d /tmp/scanbite-android04-terminal.XXXXXX)
db="$qa_dir/reference.sqlite3"
.venv/bin/python -B -m backend.scripts.import_reference_data \
  --manifest backend/tests/fixtures/reference_data/manifest.json --db "$db" &&
SCANBITE_DB_PATH="$db" .venv/bin/python -B -m uvicorn backend.app.main:app \
  --host 127.0.0.1 --port 8001 --access-log
```

Во втором окне. Если подключено несколько устройств, предварительно установить `ANDROID_SERIAL` в серийный номер эмулятора из первого вывода ADB.

```bash
cd /Users/vladislav/Documents/programmingKotlin/ScanBite
export PATH="$HOME/Library/Android/sdk/platform-tools:$PATH"
adb devices -l &&
curl --noproxy '*' -fsS http://127.0.0.1:8001/health &&
./gradlew :app:assembleDebug -PscanApiBaseUrl=http://10.0.2.2:8001/ &&
adb install -r app/build/outputs/apk/debug/app-debug.apk &&
adb shell am start -n com.example.scanbite/.MainActivity
```

После установки отправить снимок именно из ScanBite и сопоставить время нажатия со строкой `POST /api/v1/scan` в первом окне. Проверка `curl /health` сама по себе не подтверждает запрос из Android. Для переноса PNG и ручных шагов использовать разделы выше.

```bash
./gradlew :app:connectedDebugAndroidTest -PscanApiBaseUrl=http://10.0.2.2:8001/ \
  -Pandroid.testInstrumentationRunnerArguments.class=com.example.scanbite.ui.result.ResultScreenTest,com.example.scanbite.ui.ScanNavigationTest,com.example.scanbite.data.preferences.AllergenStoreTest
```

## Повторная серверная проверка QA-ANDROID-04-01

Использован исходный `/tmp/scanbite-android04-fixtures.e1Pg6L/qa-contains.png` из первого прогона, без пересоздания. Размер — 9 079 байт, SHA-256 — `c49ad527e97fd636b3abdffef5552a8666551b2bad82757919a2c1436254ee79`.

### Реальный OCR и HTTP-ответ

Отправил `POST /api/v1/scan` с `photo=qa-contains.png`, `allergens=["арахис"]` и без `barcode`. `ScanHTTPCase` передал HTTP/1.1 через Uvicorn H11 по паре локальных сокетов и создал временную SQLite с контрольным справочником. PaddleOCR работал с настоящими моделями `PP-OCRv5_mobile_det` и `eslav_PP-OCRv5_mobile_rec` из копии кеша. Подмен в этом запросе не было. Каталог и Ollama для этой ветки не требовались.

Команда воспроизведения запроса из корня проекта:

```bash
qa_cache=$(mktemp -d /tmp/scanbite-qa-04-01.XXXXXX)
trap 'rm -rf "$qa_cache"' EXIT
cp -R "$HOME/.paddlex/official_models" "$qa_cache/"
export QA_PEANUT_PNG=/tmp/scanbite-android04-fixtures.e1Pg6L/qa-contains.png
PADDLE_PDX_CACHE_HOME="$qa_cache" PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK=True \
  .venv/bin/python -B - <<'PY'
import json
import os
import unittest
from pathlib import Path

from backend.tests.test_scan_api import ScanHTTPCase, _text

class OriginalImage(ScanHTTPCase):
    async def test_original_png(self):
        photo = Path(os.environ["QA_PEANUT_PNG"])
        status, body = await self.post(
            ("photo", photo.read_bytes(), photo.name, "image/png"),
            _text("allergens", '["арахис"]'),
        )
        print(status, json.dumps(body, ensure_ascii=False, indent=2))
        self.assertEqual(status, 200)

unittest.main(verbosity=2)
PY
```

Фактические поля ответа HTTP `200`:

```json
{
  "status": "ok",
  "catalog_status": "not_checked",
  "composition": {
    "source": "uploaded_photo_ocr",
    "text": "Состав: овёс, арахiс."
  },
  "allergen_warnings": [
    {
      "kind": "possible_match",
      "allergen": "арахис",
      "evidence": "арахiс",
      "message": "Возможное совпадение. Проверьте упаковку"
    }
  ],
  "summary": null
}
```

| Проверка | Ожидание | Фактический результат | Статус |
| --- | --- | --- | --- |
| Распознавание текста исходного PNG | «Состав: овёс, арахис.» | OCR снова заменил кириллическую «и» на латинскую `i` (U+0069). | ошибка — открытое ограничение OCR |
| Анализ результата OCR | Для «арахiс» сохранить исходное написание в `composition.text` и `evidence`, вернуть одно `possible_match` с просьбой проверить упаковку и `summary=null`. При точном чтении «арахис» ожидалось бы `contains`. | Исходное «арахiс» сохранено в обоих полях. Получены ровно одно `possible_match`, просьба проверить упаковку и `summary=null`. | пройдено |

### Анализ аллергенов без OCR

```bash
.venv/bin/python -B -m unittest backend/tests/test_ingredient_analysis.py -v
```

Ожидалось успешное выполнение набора. Фактически `Ran 10 tests in 0.020s`, `OK`, код `0`. В наборе прошёл и регрессионный тест `test_qa_android_04_01_preserves_uncertain_ocr_peanut_match`. [Тесты анализа ингредиентов](../../backend/tests/test_ingredient_analysis.py)

Отдельно вызвал `analyze_composition(text, ["арахис"], repository, source="uploaded_photo_ocr", qwen_client=client)` для трёх строк ниже. Использована отдельная временная SQLite из того же контрольного манифеста. OCR пропущен, клиент Ollama подменён на `Mock(spec=OllamaClient)` с `ConnectionRefusedError("QA fallback")`. Прямые проверки HTTP и анализатора вместе дали `Ran 2 tests in 3.466s`, `OK`.

| Вход | Ожидаемый результат | Фактический результат | Статус |
| --- | --- | --- | --- |
| «Состав: овёс, арахис.» | `contains`, исходное «арахис» в `evidence`. | Одно `contains`; `evidence="арахис"`; «Содержит арахис»; `summary=null`, 0 вызовов подмены Ollama. | пройдено |
| «Состав: овёс. Может содержать следы арахиса.» | `may_contain`, полная фраза о следах в `evidence`. | Одно `may_contain`; `evidence="Может содержать следы арахиса."`; «Возможны следы арахиса»; `summary=null`, 0 вызовов подмены Ollama. | пройдено |
| «Состав: овёс. Без арахиса.» | Предупреждений нет. | `allergen_warnings=[]`. Один вызов подмены Ollama, возвращено `summary.source=template` с пояснением об овсе. | пройдено |

**Итог QA-ANDROID-04-01 — ограничение OCR остаётся открытым.** Анализатор корректно обрабатывает как ошибочное распознавание, так и русские фразы прямого упоминания, следов и отрицания.

## Сверка прогона из Terminal macOS

К текущему сообщению не приложены вывод Terminal, строка из журнала FastAPI и результат на экране. Фактических данных нового прогона пока нет. Предыдущие результаты сервера и JVM сохранены выше. Сценарий QA-ANDROID-04-01 повторно не запускался.

| Проверка | Критерий | Фактический результат | Статус |
| --- | --- | --- | --- |
| ADB, сборка и запуск | ADB показывает эмулятор со статусом `device`. Debug-сборка с `scanApiBaseUrl=http://10.0.2.2:8001/` успешно установлена и запущена. FastAPI слушает порт `8001`. | Вывод команд из Terminal не получен. Точный блокер нового запуска неизвестен. | не выполнено |
| Связь Android → FastAPI | В журнале есть `POST /api/v1/scan`, который можно сопоставить с нажатием «Отправить» в ScanBite. На экране показан ожидаемый для отправленного кадра результат. | Строка POST и результат на экране не получены. | не выполнено |
| Инструментальные и ручные проверки | Получены результаты трёх инструментальных классов и наблюдения по сценариям ниже. | Результаты нового прогона на эмуляторе не получены. | не выполнено |

### Порядок оставшихся проверок на эмуляторе

1. Сверить вывод ADB, сборки, установки и запуска FastAPI. При остановке на ошибке зафиксировать первую неуспешную команду и её точный вывод. Возобновить с этого шага после устранения блокера.
2. Отправить из ScanBite `qa-result.png` без штрихкода и без личных аллергенов. Сопоставить время действия с `POST /api/v1/scan`. На экране ожидаются распознанный состав, добавки и шаблонное пояснение при недоступном Ollama.
3. Выполнить `ResultScreenTest`, `ScanNavigationTest` и `AllergenStoreTest`. Зафиксировать результаты каждого класса.
4. Добавить «молоко» и «арахис», перезапустить приложение и сверить список. На `qa-milk.png` и `qa-traces.png` проверить красные плашки перед составом. На `qa-blank.png` проверить пересъёмку и сохранение дополнительного фото.
5. Воспроизвести сетевую ошибку, восстановить тестовый сервер и дважды нажать «Повторить отправку». Сосчитать новые строки POST в журнале.
6. Закрыть оставшиеся проверки камеры, галереи, отмены и отказа в разрешении, кода на обоих снимках и приоритета фото каталога. Зафиксировать, использовалась ли подмена каталога.

## Повтор четырёх случаев QA-ANDROID-04-01, 30 ноября 2026

Использован исходный `qa-contains.png` по пути `/tmp/scanbite-android04-fixtures.e1Pg6L/qa-contains.png`. SHA-256 остался `c49ad527e97fd636b3abdffef5552a8666551b2bad82757919a2c1436254ee79`. Выполнен прямой вызов `recognize_composition(photo.read_bytes())` настоящими моделями `PP-OCRv5_mobile_det` и `eslav_PP-OCRv5_mobile_rec`. Полученный текст передан в текущий `analyze_composition` с `allergens=["арахис"]` и отдельной временной SQLite из контрольного манифеста.

Выполненная команда из корня проекта:

```bash
qa_dir=/tmp/scanbite-qa-peanut-recheck.KQ7moK
PADDLE_PDX_CACHE_HOME="$qa_dir" PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK=True \
  PYTHONPATH="$PWD" .venv/bin/python -B "$qa_dir/check.py"
```

Скрипт копировал модели из существующего кеша. Для трёх текстовых сценариев OCR не вызывался. Клиент Ollama подменён исключением `ConnectionRefusedError("QA fallback")`. Каталог не использовался. HTTP-запросов и запуска Android в этом прогоне не было.

| Случай и входные данные | Ожидаемый результат | Фактический результат | Статус |
| --- | --- | --- | --- |
| Настоящий OCR исходного `qa-contains.png`, на изображении «Состав: овёс, арахис.» | При чтении «арахiс» — `possible_match`. | Фактический текст OCR и `composition.text` — `Состав: овёс, арахiс.` с латинской `i`. Одно `possible_match`, `evidence="арахiс"`, сообщение «Возможное совпадение. Проверьте упаковку», `summary=null`, 0 вызовов Ollama. | пройдено для обработки OCR |
| Прямой вход анализатора «Состав: овёс, арахис.» | Одно `contains`. | `composition.text` сохранён. `kind=contains`, `evidence="арахис"`, «Содержит арахис», `summary=null`, 0 вызовов Ollama. | пройдено |
| Прямой вход анализатора «Состав: овёс. Может содержать следы арахиса.» | Одно `may_contain`. | `composition.text` сохранён. `kind=may_contain`, `evidence="Может содержать следы арахиса."`, «Возможны следы арахиса», `summary=null`, 0 вызовов Ollama. | пройдено |
| Прямой вход анализатора «Состав: овёс. Без арахиса.» | Предупреждений нет. | `composition.text` сохранён, `allergen_warnings=[]`. После одного вызова подмены Ollama получено `summary.source=template`, текст «По данным USDA, ингредиент «овёс» содержит клетчатку и магний.» | пройдено |

Дополнительно независимо от результата OCR передана точная строка `Состав: овёс, арахiс.` на вход анализатора. Получены те же `possible_match`, исходный `evidence="арахiс"` и `summary=null`. Статус — **пройдено**.

Код выхода скрипта `0`, итоговая строка `PASS: real OCR and 4 analyzer controls`. Все проверки анализа прошли. **QA-ANDROID-04-01 остаётся открытым ограничением распознавания:** настоящий PaddleOCR снова смешал алфавиты в слове «арахис». Анализатор сохранил исходное написание и выдал предусмотренное сомнительное совпадение.
