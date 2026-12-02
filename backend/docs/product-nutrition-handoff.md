# Передача QA: пищевая ценность в properties.text

Дата: 2026-11-30. Android не изменялся. Формат `properties: {source, text}` сохранён.

## Изменения

- `backend/app/analysis/product_nutrition.py`: отдельная модель показателей готового продукта, чтение OFF nutriments и таблицы OCR, шаблон с основой измерения и единицами. Энергия (ккал либо кДж), белки, жиры, углеводы; допускаются неполные данные и нулевые значения. Значения разных основ не смешиваются. Отрицательные, нечисловые и неограниченные значения пропускаются.
- `backend/app/services/open_food_facts.py`: запрашивает nutriments, nutrition_data_per, product_quantity_unit, serving_size; сохраняет показатели в CatalogProduct.nutrition. Строковый штрихкод не преобразуется в число.
- `backend/app/services/ocr.py`: отдельный проход таблицы с координатами. Числа сопоставляются заголовкам по расположению, а не фиксированному порядку. При необходимости увеличивается область таблицы; противоречивые чтения отбрасываются. Только в подтверждённой таблице учитываются наблюдавшиеся ошибки шрифта: «*УПЫ»/«ЖУПЫ» для заголовка «ЖИРЫ», `r` для «г», `1ОО` для «100», `kcan` для «ккал». Никакой общей нечёткой замены в составе и аллергенах нет. Таблицы с несколькими основами измерения пока консервативно пропускаются.
- `backend/app/services/scan_service.py`: сначала OFF; если питательных данных нет — OCR загруженного фото. Ошибка необязательного прохода таблицы не отменяет анализ состава. Шаблон без Qwen.
- `backend/app/analysis/composition_properties.py`, `backend/app/analysis/__init__.py`, `backend/app/services/qwen.py`: объединение показателей продукта и отдельно обозначенных справочных фактов USDA; HTTP-путь не вызывает Qwen, включая прежний summary. При аллергене summary=null, properties сохраняется.
- `backend/tests/test_product_nutrition.py`, `backend/tests/test_scan_api.py`: новые проверки и изменение HTTP-проверки summary на шаблон без вызова модели.
- `docs/scan-api.md`: правила источников, основы и частичных данных.

## Фактические прогоны

Исходное фото: `backend/tests/fixtures/result-analysis/doshirak-kimchi.png`. На этикетке вручную проверены 440 ккал/1840 кДж, жиры 19 г, белки 8 г, углеводы 60 г на 100 г. В запросе нет barcode (4607065580223 не использовался), allergens=[].

FastAPI POST выполняется через настоящий Uvicorn HTTP/1.1 и Unix socketpair — без TCP listener, запрещённого средой. PaddleOCR 3.7.0, PaddlePaddle 3.2.0, PP-OCRv5_mobile_det/eslav_PP-OCRv5_mobile_rec; производственная SQLite открывается только для чтения. Ответ 200, status=ok, catalog_status=not_checked:

```json
{"source":"template","text":"На 100 г: 440 ккал, белки — 8 г, жиры — 19 г, углеводы — 60 г."}
```

Добавки остались: E536, E501(i), E412, E452(i), E621. Полные JSON до/после находятся в `backend/tests/fixtures/result-analysis/before-kimchi-nutrition.json` и `after-kimchi-nutrition.json`. Координаты и исходные строки OCR — `kimchi-nutrition-ocr.json`.

Реальный запрос OFF для 3017620422003 выполнен. DNS среды возвращает `URLError(gaierror(8, 'nodename nor servname provided, or not known'))`. Изолирующий POST с этим barcode и белым изображением вернул 503 catalog_unavailable; `properties.text` в этом ответе отсутствует. Сохранён `off-nutrition-live.json`. Это **не успешная проверка пищевой ценности реального OFF**. Интеграционная проверка с подменённым ответом OFF прошла через весь FastAPI-путь: русский состав + заполненные nutriments дают ожидаемую сводку; E100 и предупреждение contains сохраняются, OCR и Qwen не вызываются. Подменённые значения не заявляются данными реального товара.

## Команды

Из корня репозитория (требуются уже установленные OCR-модели):

```bash
PADDLE_PDX_CACHE_HOME=/tmp/scanbite-android04-fixtures.e1Pg6L \
PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK=True \
SCANBITE_LIVE_OCR=1 SCANBITE_LIVE_OFF=1 \
.venv/bin/python -B -m unittest discover -s backend/tests
```

Для повторения только нового сценария:

```bash
PADDLE_PDX_CACHE_HOME=/tmp/scanbite-android04-fixtures.e1Pg6L \
PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK=True \
SCANBITE_LIVE_OCR=1 SCANBITE_LIVE_OFF=1 \
.venv/bin/python -B -m unittest backend.tests.test_product_nutrition
```

Обычный запуск вне ограниченной среды (здесь TCP-сервер не запускался):

```bash
SCANBITE_DB_PATH="$PWD/backend/data/scanbite.sqlite3" \
PADDLE_PDX_CACHE_HOME=/tmp/scanbite-android04-fixtures.e1Pg6L \
PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK=True \
.venv/bin/python -m uvicorn backend.app.main:app --host 0.0.0.0 --port 8000
```

```bash
curl -sS http://127.0.0.1:8000/api/v1/scan \
  -F 'photo=@backend/tests/fixtures/result-analysis/doshirak-kimchi.png;type=image/png' \
  -F 'allergens=[]'
curl -sS http://127.0.0.1:8000/api/v1/scan \
  -F 'photo=@backend/tests/fixtures/result-analysis/doshirak-kimchi.png;type=image/png' \
  -F 'barcode=3017620422003' -F 'allergens=[]'
```

Во втором запросе проверять catalog_status=found и источник состава: при unavailable сводка относится к загруженному фото, а не товару OFF. Запрос с этим фото и allergens=["соя"] должен сохранить предупреждение перед сводкой и отдельные карточки добавок.

## USDA и Android

В `backend/data/scanbite.sqlite3`: usda_profiles=0, ingredient_usda_links=0. Рабочая база не изменена. Для импорта нужны подтверждённые CSV Foundation Foods 2026-10 v2 и SR Legacy 2018-04 (food.csv, nutrient.csv, food_nutrient.csv), снимок OFF с SHA и verified_links.csv со сверенными формой/обработкой ингредиента, fdc_id и происхождением. Формат и команда импорта — `backend/data/README.md`. Тестовые профили не импортировать в рабочую базу. Объединение и атрибуция фактов USDA проверены на отдельной синтетической SQLite; показатели ингредиентов не выдаются за показатели продукта.

Android уже читает response.properties.text в CompositionProperties и выводит result.properties.text в BreadPanel; предупреждения выводятся первыми, добавки отдельно. Фактическое отображение не проверено: `/Users/vladislav/Library/Android/sdk/platform-tools/adb devices -l` не запустил daemon: `could not install *smartsocket* listener: Operation not permitted`. Требуется на устройстве отправить исходное фото, проверить точный текст, затем повторить с персональным аллергеном и убедиться в приоритете предупреждения.

## Итог проверки

Финальный полный запуск: `Ran 71 tests in 35.951s — OK (skipped=1)`: 70 проверок прошли, одна проверка успешной загрузки реальной карточки OFF пропущена после фактического POST из-за catalog_unavailable/DNS. Реальный OCR кимчи и контрольной этикетки, HTTP-сериализация, значения/основы/единицы, частичные и пустые данные, источники USDA, отдельные добавки, предупреждения и отсутствие вызова Qwen проверены. Вывод полного запуска сохранён в `/tmp/scanbite-nutrition-tests-final.log`. Прежний live-тест с OFF также выдал `200 unavailable uploaded_photo_ocr template`; это успешный OCR-fallback, а не проверка nutriments OFF.
