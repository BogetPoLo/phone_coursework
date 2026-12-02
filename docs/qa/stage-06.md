# ScanBite. Проверка HTTP API сканирования

## Подготовка и запуск

Из корня проекта используйте существующее `.venv` с Python 3.13. Если окружения ещё нет, создайте его командой `uv venv --python 3.13 .venv`.

```bash
uv pip install --python .venv/bin/python -r backend/requirements.txt

qa_dir="$(mktemp -d /tmp/scanbite-api.XXXXXX)"
db="$qa_dir/reference.sqlite3"
.venv/bin/python -B -m backend.scripts.import_reference_data \
  --manifest backend/tests/fixtures/reference_data/manifest.json --db "$db" &&
SCANBITE_DB_PATH="$db" .venv/bin/python -B -m uvicorn backend.app.main:app \
  --host 127.0.0.1 --port 8000
```

Для сканирования нужен импортированный справочник SQLite. Для производственного импорта используйте [манифест полной базы](../../backend/data/README.md). Для OCR нужны модели `PP-OCRv5_mobile_det` и `eslav_PP-OCRv5_mobile_rec`. При первом запуске OCR потребуется доступ к источнику моделей или заранее заполненный кэш. Для получения `summary.source=qwen` нужен Ollama на `127.0.0.1:11434` с моделью `qwen3:4b-instruct-2507-q4_K_M`.

Маршрут — `http://127.0.0.1:8000/api/v1/scan`. Схема — `http://127.0.0.1:8000/openapi.json`. [Контракт](../scan-api.md)

## HTTP-запросы

Из корня проекта в другом терминале:

```bash
url=http://127.0.0.1:8000/api/v1/scan
photo=docs/qa/fixtures/ocr-ru-synthetic.png

# Следы арахиса. Ожидаются 200, may_contain и summary: null.
curl -sS -i "$url" -F "photo=@$photo;type=image/png" --form-string 'allergens=["арахис"]'

# При выключенном Ollama ожидаются 200, ok и summary.source=template.
curl -sS -i "$url" -F "photo=@$photo;type=image/png" --form-string 'allergens=[]'

# Известный товар. При доступном каталоге ожидаются 200, found и карточка товара.
curl -sS -i "$url" -F "photo=@$photo;type=image/png" --form-string 'barcode=3017620422003' \
  --form-string 'allergens=[]'

# Отсутствующий товар. Укажите штрихкод, для которого каталог подтвердил отсутствие карточки.
# Ожидаются 200, not_found, uploaded_photo_ocr и product: null.
curl -sS -i "$url" -F "photo=@$photo;type=image/png" --form-string "barcode=$qa_missing_barcode" \
  --form-string 'allergens=[]'

# Белый PNG. Ожидаются 200, unreadable_photo и retake_ingredients_photo.
qa_photo_dir="$(mktemp -d /tmp/scanbite-api-photo.XXXXXX)"
blank="$qa_photo_dir/blank.png"
.venv/bin/python -B -c 'import cv2,numpy as np,sys; assert cv2.imwrite(sys.argv[1], np.full((280,1120,3),255,dtype=np.uint8))' "$blank" &&
curl -sS -i "$url" -F "photo=@$blank;type=image/png" --form-string 'allergens=[]'
```

Контрольный [PNG](fixtures/ocr-ru-synthetic.png) синтетический. Для проверки товара на реальном фото подставьте снимок упаковки с соответствующим штрихкодом. Выбор `catalog_text` можно проверять на карточке, у которой Open Food Facts сейчас возвращает русский состав. [Open Food Facts API v2](https://openfoodfacts.github.io/documentation/docs/Product-Opener/v2/products/get-product-by-code/)

## Фактическая проверка backend-server

Запуск Uvicorn на TCP-порту `8000` отклонён средой с `[Errno 1] Operation not permitted`. В автоматическом прогоне HTTP/1.1 запросы с бинарными multipart-фото передавались протоколу Uvicorn H11 через локальную пару сокетов. Использована временная SQLite с контрольным импортом.

| Сценарий | Фактический результат | Компоненты |
| --- | --- | --- |
| Известный штрихкод `3017620422003`, синтетический PNG, Ollama выключен | HTTP `200`, `ok / unavailable / uploaded_photo_ocr`, `summary.source=template` | Реальные HTTP, OCR и SQLite. Запрос в Open Food Facts остановился на DNS, Ollama не слушал порт. |
| Синтетический PNG без штрихкода, личный аллерген «арахис» | HTTP `200`, `ok / not_checked / uploaded_photo_ocr`, `may_contain`, `summary=null` | Реальные HTTP, OCR и SQLite. |
| Тот же PNG, товар отсутствует, личный аллерген «арахис» | HTTP `200`, `ok / not_found / uploaded_photo_ocr`, `may_contain`, `summary=null` | Реальные HTTP, OCR и SQLite. Отсутствие товара подменено. |
| Белый PNG | HTTP `200`, `unreadable_photo / not_checked`, `retake_ingredients_photo` | Реальные HTTP и OCR на сгенерированном PNG. |
| Товар найден, два фото, модель выбрала разрешённое предложение, ошибки запроса и зависимости | Подтверждены `catalog_text`, `catalog_photo_ocr`, поля добавок и профиля, ответ `summary.source=qwen`, статусы `400/415/422/500/503` | Реальные HTTP и SQLite. Для соответствующих тестов подменены каталог, распознавание и ответ модели. |

Тесты с подменами:

```bash
.venv/bin/python -B -m unittest discover -s backend/tests
```

Полный прогон с установленными моделями и выключенным Ollama:

```bash
SCANBITE_LIVE_OCR=1 .venv/bin/python -B -m unittest discover -s backend/tests
```

Открытые проверки — TCP-запуск в обычном окружении, найденная карточка и подтверждённое отсутствие товара через доступный Open Food Facts, OCR реальной русскоязычной этикетки, реальные профили из полного импорта и живой ответ Qwen. Сквозной прогон с Android выполняется после подключения клиента.

## Независимая проверка QA этапа 6

Критерии сверены с [AGENTS.md](../../AGENTS.md) и [контрактом](../scan-api.md). Для передачи использованы команды и сценарии из начала этого файла. Отдельный блок «Передача QA» к сообщению не приложен.

Изолированный запуск на свободном TCP-порту недоступен в текущей среде. Попытка `socket.bind(("127.0.0.1", 0))` вернула `PermissionError(1, 'Operation not permitted')`. Поэтому действительные HTTP/1.1 запросы с бинарным multipart прошли через Uvicorn H11 по паре локальных сокетов. FastAPI, парсер multipart, декодирование фото, анализ, SQLite и сериализация ответа вызваны обычным путём. Рабочая база не использовалась. Контрольный справочник импортирован во временную SQLite.

### Команды и результаты прогонов

```bash
.venv/bin/python -B -m unittest discover -s backend/tests -p test_scan_api.py -v
```

Ожидались семь успешных HTTP-тестов и четыре пропуска без флага настоящего OCR. Получено `Ran 11 tests in 0.384s`, `OK (skipped=4)`. Статус — **пройдено**. Четыре пропуска сняты в следующем прогоне.

```bash
qa_cache=$(mktemp -d /tmp/scanbite-stage06.XXXXXX)
trap 'rm -rf "$qa_cache"' EXIT
cp -R "$HOME/.paddlex/official_models" "$qa_cache/"
PADDLE_PDX_CACHE_HOME="$qa_cache" PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK=True SCANBITE_LIVE_OCR=1 \
  .venv/bin/python -B -m unittest discover -s backend/tests -v
```

Ожидался полный прогон без пропусков. Получено `Ran 47 tests in 5.647s`, `OK`, код выхода `0`. Статус — **пройдено**. В четырёх сценариях `ScanOCRHTTPTest` использовано настоящее распознавание моделями `PP-OCRv5_mobile_det` и `eslav_PP-OCRv5_mobile_rec` из кеша. Остальные сценарии HTTP используют подмены там, где это указано ниже. [Реализация HTTP-прогона](../../backend/tests/test_scan_api.py)

### Фактические HTTP-ответы

Все перечисленные ответы были `application/json`. Вывод тел четырёх сценариев с настоящим OCR получен дополнительным прогоном `ScanOCRHTTPTest` с печатью результата `post` (`Ran 4 tests in 5.619s`, `OK`).

| Сценарий и входные данные | Сервисы и фото | Ожидаемый результат по контракту | Фактический результат | Статус |
| --- | --- | --- | --- | --- |
| Известный штрихкод `3017620422003`; `allergens=[]` | Русский синтетический PNG, настоящий OCR. Запрос к реальному OFF завершился на DNS. | При недоступном каталоге и читаемом фото — `200 ok / unavailable`, `uploaded_photo_ocr`, `product=null`. | Получены все ожидаемые поля. Текст OCR: `Состав: овсяные хлопья, сахар.\nВозможны следы арахиса.` | пройдено для ветки сбоя каталога. Карточка реального товара — не выполнено из-за DNS. |
| Найденная карточка, два файла и `barcode=0123456789012` | Два синтетических вложения; подмена OFF даёт русскоязычную карточку. | `200 ok / found`, `catalog_text`, штрихкод сохраняет ведущий ноль, OCR не вызывается. | Получен `200 ok / found`, `catalog_text`, карточка «Овсяный продукт» с URL изображения. Ведущий ноль сохранён, вызовов OCR — 0. | пройдено с подменой |
| Читаемый русский состав при отсутствии товара; `barcode=0123456789012`, `allergens=["арахис"]` | Русский синтетический PNG, настоящий OCR. OFF подменён ответом об отсутствии товара. | `200 ok / not_found`, `uploaded_photo_ocr`, `product=null`, сообщение об отсутствии товара, анализ состава продолжается. | Получены ожидаемые значения, `message="Товар пока не найден в каталоге"`, `next_action=null`. Состав выделен полностью, есть предупреждение `may_contain`, `summary=null`. | пройдено с подменой каталога |
| Следы аллергена без штрихкода; `allergens=["арахис"]` | Русский синтетический PNG и настоящий OCR. OFF пропущен. | `200 ok / not_checked`, `may_contain` с исходной фразой, `summary=null`. | Одно предупреждение для «арахис», `evidence="Возможны следы арахиса."`, `message="Возможны следы арахиса"`. `summary=null`. В отдельном HTTP-тесте с подменой проверено 0 вызовов `OllamaClient.chat` при предупреждении. | пройдено |
| Нечитаемое фото без кода; `allergens=[]` | Сгенерированный белый PNG, настоящий OCR. | `200 unreadable_photo / not_checked`, `composition=null`, `retake_ingredients_photo`. | Статусы и действие совпали. `product`, `composition`, `summary` равны `null`, три массива анализа пусты. Сообщение «Не удалось прочитать состав. Сфотографируйте этикетку ещё раз». | пройдено |
| Недоступный Ollama; запрос с `3017620422003`, `allergens=[]` | Реальный клиент Ollama без подмены, порт недоступен. Настоящий OCR на синтетическом PNG. | `200 ok`, `summary.source=template`, состав сохранён. | `200 ok`, `summary={"source":"template","text":"В составе указаны следующие ингредиенты: «овсяные хлопья» и «сахар»."}`, `allergen_warnings=[]`. | пройдено |
| Сбой OCR или каталога без запасного источника | Синтетический PNG, исключения зависимостей подменены. | `503 technical_error`, `error.retryable=true`. | `503 technical_error` с кодами `ocr_unavailable` и `catalog_unavailable`, `retryable=true`. Для неверного запроса отдельно подтверждены `400/415/422` и `retryable=false`. Подмена внутреннего исключения дала `500 technical_error`. | пройдено с подменами |

В четырёх распечатанных ответах HTTP 200 присутствуют все девять полей контракта. Тесты с подменами также подтвердили `catalog_photo_ocr`, ответ с `summary.source=qwen`, поля добавок и `basis=per_100g_ingredient`. На проверенных ветках несоответствий контракту не обнаружено.

### Ограничения проверки реальных сервисов

- Прямой вызов `find_product("3017620422003")` вернул `CatalogUnavailable: Could not read the Open Food Facts response`. Причина — `URLError(gaierror(8, 'nodename nor servname provided, or not known'))`. **Не выполнено:** получение карточки из реального OFF и подтверждение отсутствующего товара через реальный OFF.
- `curl --noproxy '*' -sS -i --connect-timeout 2 --max-time 4 http://127.0.0.1:11434/api/tags` завершился кодом `7` с сообщением `curl: (7) Failed to connect to 127.0.0.1 port 11434 after 0 ms: Couldn't connect to server`. Проверка шаблона при недоступности пройдена, ответ настоящей модели — **не выполнено**.
- **Не выполнено:** прогон по TCP из отдельного клиента из-за запрета `bind`, чтение фотографии реальной упаковки из-за отсутствия такого снимка в материалах проверки и прогон с полными справочниками. Все изображения в выполненных запросах — синтетический PNG с русским текстом либо сгенерированный белый PNG.

### Сценарии для Android

Все сценарии ниже — **не выполнено** в этом серверном прогоне: нужен Android-клиент на устройстве или эмуляторе и доступный по TCP сервер.

1. Снять этикетку с читаемым штрихкодом камерой и выбрать снимок из галереи. Проверить, что ML Kit вызывается перед отправкой, код передаётся строкой с ведущими нулями, а `allergens` — JSON-массивом UTF-8.
2. Отправить два отдельных снимка. Проверить поля `photo` и `barcode_photo`, сохранение обоих URI и отображение фото товара из каталога либо исходных снимков. Повторить без считанного штрихкода.
3. Проверить найденный и отсутствующий товар на реальных фото. При `ok/not_found` показать результат OCR и сообщение каталога без предложения переснять читаемую этикетку.
4. Проверить красную плашку перед составом для `contains` и `may_contain`, текст «Возможное совпадение. Проверьте упаковку» для `possible_match` и отсутствие пояснения при предупреждении.
5. Проверить сообщения и повторную съёмку при `unreadable_photo` со статусами `found`, `not_found`, `not_checked`. Редактор OCR не должен открываться. При `503` и `retryable=true` повторить отправку тех же фото. Проверить отображение ошибок `422` и `500`.
6. Проверить показ русского пояснения из `template` при недоступном Ollama и из `qwen` при доступной модели. Сверить отображение добавок, исходного неизвестного E-кода и подписи «на 100 г ингредиента».
