# Передача Android и QA

## Причины и изменения

Фото «Доширак кимчи» найдено в `/private/tmp/scanbite-photo.MmrH9J/doshirak-kimchi.png` и сохранено для воспроизведения в `backend/tests/fixtures/result-analysis/doshirak-kimchi.png`.

Работающий Python-сервер среди слушающих TCP-процессов не найден. Значение SCANBITE_DB_PATH в окружении проверки отсутствовало. Штатная `backend/data/scanbite.sqlite3` была пустым файлом. На ней реальный POST с PaddleOCR вернул HTTP 500 с `internal_error`. Найденные временные базы предыдущих запусков имели scope=fixture, два ингредиента и две добавки E100/E160A. На одной из них тот же запрос вернул HTTP 200 с тремя unknown_code.

В цепочке OCR → кандидаты → справочник → API подтверждены следующие потери.

| Видно на фото | Реальный OCR | До исправления | После исправления |
| --- | --- | --- | --- |
| E536 | Е536, повторно Е5з6 | Один кандидат, нет записи в fixture | Одна known-карточка E536 |
| E501i | Е501і | Кандидат отсутствует | E501(i), known |
| E412 | Е412 | Нет записи в fixture | E412, known |
| E452i | Е452і | Кандидат отсутствует | E452(i), known |
| E621 | E621 | Нет записи в fixture | E621, known |

Буквы римского суффикса нормализуются без изменения цифр. Е5з6 и E4I2 не превращаются в предполагаемый числовой код. Первое, правильно распознанное Е536 даёт карточку. OCR теперь начинает текст с «Состав Лапша», исключает предшествующую пищевую таблицу и заканчивает до рекламного раздела «Эффективность Кимчи». Переносы строк внутри состава соединяются для разбора вложенных списков.

Штатная база подготовлена из [выборки OFF](../../backend/data/off-label-subset/README.md). В ней восемь настоящих записей, ноль профилей USDA и ноль связей. SHA `6c1acdfe362139bf0c57e5b18d8de324cbb6de55`, конкретный источник и SHA-256 сохраняются при импорте. Для E536 назначение отсутствует. Для E452(i) русское название отсутствует. API сохраняет доступные сведения.

Предыдущая реализация полезных компонентов поддерживала только клетчатку, остальные нутриенты уходили в отдельный список, а points_of_attention всегда был пустым. Теперь полезные свойства объединены по каноническому ингредиенту с проверенными синонимами. Поддержаны белок и мононенасыщенные жиры. Положительное измерение насыщенных жиров даёт пункт внимания с точным основанием. Количество относится к 100 г ингредиента. Для картофеля без уточнённой формы вывод о быстро усваиваемом крахмале отсутствует.

Изменены `backend/app/services/ocr.py`, `backend/app/analysis/composition.py`, `ingredient_profiles.py`, `analysis/__init__.py`, `backend/app/db/repository.py`, `backend/app/api/schemas.py`, `backend/scripts/import_reference_data.py`, тесты анализа и Qwen, добавлены выборка справочника, контрольные изображения и тест `backend/tests/test_result_analysis.py`. Qwen получает плоский набор тех же подтверждённых свойств. Его whitelist и запасной шаблон продолжают работать через существующий qwen.py.

## JSON до и после

Полные фактические ответы сохранены рядом с изображениями.

- [До, пустая штатная база](../../backend/tests/fixtures/result-analysis/before-default.json), HTTP 500.
- [До, временная fixture-база](../../backend/tests/fixtures/result-analysis/before-fixture.json), HTTP 200.
- [После, реальное фото](../../backend/tests/fixtures/result-analysis/after-doshirak-kimchi.png.json), HTTP 200.
- [После, контрольный PNG](../../backend/tests/fixtures/result-analysis/after-additives-control.png.json), HTTP 200.
- [После, сгруппированные свойства и пункт внимания](../../backend/tests/fixtures/result-analysis/after-synthetic-properties.json), результат анализатора на синтетической SQLite, проверенный схемой API.
- [OCR до](../../backend/tests/fixtures/result-analysis/ocr-before.json) и [OCR после](../../backend/tests/fixtures/result-analysis/ocr-after.json).

Сокращённый результат до исправления на fixture-базе содержал коды E536, E412, E621 со статусом unknown_code. После исправления все пять карточек реального фото имеют status=known. Контрольный PNG дал E100, E412, E452(i), E501(i), E536, E621 и unknown_code E9999. Пустые полезные списки на реальном фото отражают отсутствие профилей USDA в загруженной выборке.

Для нового Android-экрана используйте `beneficial_components[].explanation` и `properties[]`. Пример карточки на синтетическом профиле — «овёс — клетчатка, магний». Прежние name/amount/unit/basis/source сохранены и отражают первое свойство. Витамины и минералы также доступны в прежнем vitamins_and_minerals. Новый пункт внимания содержит ingredient, explanation, properties и source с kind=usda, entry_id, version, origin. Все поля source текущего Android DTO сохраняются. [Полный контракт и JSON](../scan-api.md)

Существующий скомпилированный сериализатор Android проверен на JVM с `ignoreUnknownKeys=true`. Он прочитал три сохранённых расширенных ответа, включая непустой пункт внимания с источником USDA, и три успешных примера из контракта.

## Запуск и проверки

Из корня проекта, Python 3.13 в `.venv/bin/python`.

```bash
.venv/bin/python -B -m backend.scripts.import_reference_data \
  --manifest backend/data/off-label-subset/manifest.json --db backend/data/scanbite.sqlite3

SCANBITE_DB_PATH="$PWD/backend/data/scanbite.sqlite3" \
  .venv/bin/python -B -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8011
```

```bash
curl -sS -i http://127.0.0.1:8011/api/v1/scan \
  -F 'photo=@backend/tests/fixtures/result-analysis/doshirak-kimchi.png;type=image/png' \
  --form-string 'allergens=[]'

curl -sS -i http://127.0.0.1:8011/api/v1/scan \
  -F 'photo=@backend/tests/fixtures/result-analysis/additives-control.png;type=image/png' \
  --form-string 'allergens=[]'

.venv/bin/python -B -m unittest discover -s backend/tests

SCANBITE_LIVE_OCR=1 PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK=True \
  .venv/bin/python -B -m unittest discover -s backend/tests
```

В этой среде кэш моделей перенесён в доступную для записи копию и использован `PADDLE_PDX_CACHE_HOME=/tmp/scanbite-facts-ocr.YNyS20`. Нужны PaddleOCR 3.7.0, PaddlePaddle 3.2.0 и модели PP-OCRv5_mobile_det/eslav_PP-OCRv5_mobile_rec.

Фактический полный прогон — 57 тестов, OK, включая реальные OCR-запросы обоих PNG. Подтверждены дубли и синонимы ингредиента, объединение кода/названия добавки, несколько кодов в скобках, кириллическая Е, пробелы и дефисы, неизвестный код и отказ от угадывания цифр. Проверены отсутствие профиля, пустые списки, fallback Ollama и предупреждения contains/may_contain/possible_match с пропуском модели. Белок и насыщенные жиры проверены на явно синтетическом профиле и тестовой проверенной связи. Эти величины не являются справочными данными о настоящих яйцах.

HTTP-запросы выполнялись настоящим протоколом Uvicorn H11 через socketpair. TCP-запуск на 127.0.0.1:8011 запрещён средой с `[Errno 1] operation not permitted`. Работающего URL здесь не осталось. Команды curl предназначены для локального воспроизведения.

Реальные компоненты — PaddleOCR на фото упаковки, SQLite с указанной выборкой, HTTP/1.1, недоступность локального Ollama и запасной шаблон. Подмены — каталог, ответы Qwen и synthetic USDA в серверных тестах. Полные выгрузки USDA согласованных версий и проверенные производственные связи отсутствуют. Живой Qwen недоступен. Получение товара из Open Food Facts не подтверждено из-за DNS. Полный каталог добавок требует доступного скачивания экспорта. Эти проверки остаются открытыми.
