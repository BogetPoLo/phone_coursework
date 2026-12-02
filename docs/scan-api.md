# Контракт сканирования ScanBite

`POST /api/v1/scan` — маршрут сканирования для `backend-android`. FastAPI также публикует `GET /health` и схему `GET /openapi.json`. Примеры ниже используют условные данные. Команды запуска и проверки приведены в [инструкции QA](qa/stage-06.md).

## Запрос

Тип тела — `multipart/form-data`. Клиент формирует `boundary` средствами OkHttp. Фотографии передаются бинарными частями с именем файла и типом `image/jpeg` или `image/png`.

| Поле | Тип части | Обязательность | Значение |
| --- | --- | --- | --- |
| `photo` | Файл | Да | Единственный снимок, на котором может быть состав, штрихкод или оба. При двух снимках сюда передаётся фото состава. |
| `barcode_photo` | Файл | Нет | Второй снимок, отдельно сделанный для штрихкода. |
| `barcode` | Строка UTF-8 | Нет | Товарный штрихкод, считанный ML Kit. Сохранить ведущие нули. Если код не считан, пропустить часть. Наличие `barcode_photo` и `barcode` проверяется независимо. |
| `allergens` | Строка UTF-8 с JSON-массивом `string[]` | Да | Одна текстовая часть со списком личных аллергенов, например `["арахис","молоко"]`. Для пустого списка передать `[]`. |

Перед отправкой Android пытается считать штрихкод через ML Kit даже на снимке состава. Клиент сохраняет локальные URI обоих отправленных фото для экрана результата. Если `product.image_url` задан, экран показывает фото из каталога. Иначе показывает отправленные снимки.

В Android-режиме «Штрихкод» единственный снимок из камеры или галереи передаётся в обязательной части `photo`. Дублировать его в `barcode_photo` не требуется. При двух снимках сохраняется прежнее распределение частей. Если ML Kit определил нулевой EAN-13 как UPC-A из 12 цифр, клиент использует эквивалентную строку GTIN-13 с начальным `0`. Прочитанные EAN-13 и EAN-8 сохраняются строками. Если режим «Штрихкод» не считал код, клиент предлагает повторить съёмку или заменить фото. В режиме «Состав» фото продолжает отправляться без части `barcode`, чтобы сервер мог выполнить OCR.

Каждая часть передаётся один раз. Сервер проверяет формат и возможность декодирования обоих загруженных файлов. Общий размер multipart-запроса ограничен 40 МиБ. Неизвестная или повторяющаяся часть, пустой переданный `barcode` и превышение лимита дают `422 invalid_request`.

**Один снимок.**

```bash
curl -F 'photo=@label.jpg;type=image/jpeg' \
  --form-string 'allergens=[]' \
  http://127.0.0.1:8000/api/v1/scan
```

**Два снимка и считанный штрихкод.**

```bash
curl -F 'photo=@ingredients.jpg;type=image/jpeg' \
  -F 'barcode_photo=@barcode.jpg;type=image/jpeg' \
  --form-string 'barcode=0123456789012' \
  --form-string 'allergens=["арахис","молоко"]' \
  http://127.0.0.1:8000/api/v1/scan
```

## Ответ

Ответы имеют тип `application/json`, имена полей в `snake_case` и строки в UTF-8. Клиент выбирает обработку по HTTP-коду и полю `status`.

| HTTP | `status` | Значение |
| --- | --- | --- |
| `200 OK` | `ok` | Получен читаемый состав. Предупреждения об аллергенах передаются в `allergen_warnings`. |
| `200 OK` | `unreadable_photo` | Фото декодировано, попытки получить состав завершились, но читаемого состава нет. Клиент предлагает пересъёмку без показа редактора OCR-текста. |
| `400 Bad Request` | `invalid_request` | Некорректно сформированное тело multipart. |
| `415 Unsupported Media Type` | `invalid_request` | Тип тела запроса отличается от `multipart/form-data`. |
| `422 Unprocessable Content` | `invalid_request` | Нарушены требования к частям или размеру запроса, либо фото невозможно декодировать. |
| `503 Service Unavailable` | `technical_error` | Временный сбой OCR или внешней зависимости помешал завершить анализ. Можно повторить запрос с теми же фото. |
| `500 Internal Server Error` | `technical_error` | Внутренний сбой сервера. |

Для ответа `200` все поля таблицы присутствуют. Необязательные значения имеют тип `null`, а пустые списки передаются как `[]`.

| Поле | Тип | Значение |
| --- | --- | --- |
| `status` | Строка | `ok` или `unreadable_photo`. |
| `catalog_status` | Строка | `found` — карточка найдена, `not_found` — каталог подтвердил отсутствие товара, `not_checked` — штрихкод отсутствовал, `unavailable` — запрос в каталог завершился техническим сбоем. |
| `product` | Объект или `null` | Карточка при `found`. Поля `barcode` (`string`), `name` (`string` или `null`) и `image_url` (абсолютный HTTP(S)-URL или `null`). |
| `composition` | Объект или `null` | При `ok` содержит `source`, исходный выделенный текст `text` (`string`) и `ingredients` (`Ingredient[]`). |
| `allergen_warnings` | Массив объектов | Каждый элемент содержит `kind` (`contains`, `may_contain`, `possible_match`), `allergen` (`string`), исходную фразу `evidence` (`string`) и текст для экрана `message` (`string`). |
| `additives` | Массив объектов | Каждый элемент содержит `status` (`known` или `unknown_code`), нормализованный `code`, название `name` и назначение `function` (все `string` или `null`), а также исходный фрагмент `evidence` (`string`). В `evidence` для неизвестного кода сохраняется его исходное написание. Для карточки `unknown_code` клиент выводит «Неизвестный код». |
| `ingredient_profiles` | Массив объектов | Каждый элемент содержит `ingredient` (`string`) и `profile` (объект или `null`). Экран результата не выводит отдельный раздел профилей; подтверждённые сведения входят в `properties.text`. |
| `beneficial_components` | Массив объектов `Component`. Одна карточка на справочный ингредиент с подтверждёнными свойствами. |
| `points_of_attention` | Массив объектов | Блок «На что обратить внимание». Каждый пункт содержит `name`, `explanation` (строки) и `source` (объект `CatalogReference`). Дополнительно содержит `ingredient` и `properties` (`NutrientFact[]`). Источник совместим с `CatalogReference` и допускает `kind=usda`. При отсутствии подтверждённого основания приходит `[]`. |
| `vitamins_and_minerals` | Массив объектов `NutrientFact` | Блок «Витамины и минералы». Содержит подтверждённые измерения с именем ингредиента и источником. |
| `properties` | Объект | Единая сводка для хлеба: `source="template"`, `text` (строка). Сохраняется при предупреждениях об аллергенах. |
| `summary` | Объект или `null` | Для `ok` без предупреждений содержит `source` (`qwen` или `template`) и `text` (`string`). |
| `message` | Строка или `null` | Сообщение о результате поиска или пересъёмке. |
| `next_action` | Строка или `null` | `retake_ingredients_photo` при `unreadable_photo`. При `ok` значение равно `null`. |

У `composition.source` три значения. `catalog_text` означает русский текст из первой найденной карточки Open Food Facts. `catalog_photo_ocr` означает распознавание фото состава из карточки. `uploaded_photo_ocr` означает распознавание файла `photo` из запроса. Источники проверяются в этом порядке, если они доступны. Если каталог не нашёл товар или временно недоступен, сервер продолжает обработку `photo`. При читаемом составе он возвращает `ok` со статусом каталога.

`Ingredient` содержит `name` (`string`) и `children` (`Ingredient[]`) для вложенного списка в скобках. Объект `profile` содержит `fdc_id` (`integer`), `dataset` (`foundation_foods` или `sr_legacy`), `dataset_version` (`string`), `basis` (всегда `per_100g_ingredient`) и `nutrients` (массив объектов с `name` (`string`), `amount` (`number`) и `unit` (`string`)). Клиент подписывает показатели «на 100 г ингредиента».

### Блоки результата

Поле `properties` содержит единую сводку для блока с ломтиком хлеба. Объект имеет `source="template"` и `text`. Сводка перечисляет подтверждённые свойства с указанием ингредиентов, затем основания для внимания. При отсутствии данных содержит короткое сообщение. Сохраняется при предупреждении об аллергене. Предупреждение выводится первым. Значения ингредиентов не суммируются в показатели продукта.

В начале `properties.text` выводится доступная пищевая ценность **готового продукта**: энергия, белки, жиры и углеводы. Источник — `nutriments` карточки Open Food Facts (сначала проверяется штрихкод), при отсутствии показателей — отдельный проход PaddleOCR по таблице загруженного фото. Таблица не добавляется в состав. Сохраняется основа «На 100 г», «На 100 мл» или «На порцию (…)» и единицы (ккал/кДж, г). OFF нормализованные поля `*_100g` для жидкостей подписываются на 100 мл по `product_quantity_unit`; при `nutrition_data_per=serving` приоритет имеют `*_serving`. Разные основы не смешиваются. Значения с нечитабельными числами/единицами, противоречащими показаниями OCR или неоднозначной таблицей пропускаются. Частичная сводка допустима.

Пример реального фото кимчи без штрихкода: `{"source":"template","text":"На 100 г: 440 ккал, белки — 8 г, жиры — 19 г, углеводы — 60 г."}`. Затем могут добавляться справочные сведения USDA с названиями ингредиентов; это не измерения готового продукта. Без обоих видов данных текст остаётся `Подтверждённых данных для сводки состава нет.`. В текущем этапе HTTP-обработка использует шаблон и для прежнего `summary`, без обращения к Qwen; при аллергенах прежнее `summary=null`, а `properties` сохраняется.

`NutrientFact` содержит `name` (название), `ingredient` (ингредиент-источник), `amount` (число), `unit` (единица из базы), `basis: "per_100g_ingredient"`, `basis_label: "на 100 г ингредиента"` и `source`. Поля `name`, `ingredient`, `unit`, `basis` и `basis_label` имеют тип `string`. У `source` поля `kind: "usda"`, `dataset` (`foundation_foods` или `sr_legacy`), `dataset_version` и `origin` (строки), `fdc_id` (целое число). Нулевые значения остаются в `ingredient_profiles` и не используются как подтверждение присутствия нутриента.

`Component` расширяет прежний `NutrientFact` полями `explanation` (строка для экрана, например «овёс — клетчатка, магний») и `properties` (`NutrientFact[]`). Прежние поля карточки сохраняют первое измерение для текущего Android-клиента. Для нового экрана используйте `properties` целиком. Все положительные измерения клетчатки, белка, мононенасыщенных жиров, витаминов и минералов объединяются по канонической записи ингредиента. Повторные названия и проверенные синонимы одной записи дают одну карточку. Количества и источники указаны отдельно для каждого свойства.

[Полный пример со сгруппированными свойствами и непустым пунктом внимания](../backend/tests/fixtures/result-analysis/after-synthetic-properties.json) получен на синтетической SQLite для тестирования формы ответа. [Реальное фото упаковки и контрольные HTTP-ответы](qa/result-analysis.md) используют отдельную проверяемую выборку добавок без профилей USDA.

`points_of_attention` сейчас поддерживает присутствие насыщенных жиров при положительном измерении в проверенном профиле. Пояснение содержит точное количество и подпись «на 100 г ингредиента». Оно не оценивает уровень содержания в продукте. Источник этого пункта имеет поля `kind=usda`, `entry_id=<dataset>/<fdc_id>`, `version=<dataset_version>`, `origin`. В `properties[].source` находятся полные поля USDA. Для неизвестной формы картофеля вывод о скорости усвоения крахмала отсутствует. Наличие E-кода само по себе не создаёт пункт внимания.

Все три массива возвращаются и при отсутствии подтверждённых данных. Масса ингредиентов и содержание веществ в упаковке из профиля USDA не вычисляются. Покрытие определяется загруженным снимком SQLite. Для пунктов о высоком содержании сахара, соли и других веществ нужны количественные данные о самом продукте. Запись о наличии добавки выводится в `additives`.

Предупреждения показываются перед составом. Для `contains` и `may_contain` используется красная плашка. `possible_match` сопровождается просьбой проверить упаковку. При любом предупреждении `summary` равен `null`, вызов Qwen пропускается. Блоки подтверждённых данных сохраняются. Qwen выбирает короткое пояснение из подтверждённых фактов, показанных в блоках. При недоступности Qwen тот же набор фактов используется в шаблоне. Если фактов нет, `summary.source` равен `template` с текстом «Подтверждённых характеристик для пояснения недостаточно.».

Поля добавлены к существующему ответу. Текущая Android-сборка читает прежние ключи. Новому клиенту можно задавать значения по умолчанию `[]` для трёх массивов, чтобы поддержать ответы прежнего сервера.

### Пищевые добавки

При недоступной SQLite, нарушенной схеме или пустом справочнике добавок сервер возвращает `503 technical_error` с `error.code="reference_unavailable"`. Отсутствие отдельного кода в доступном справочнике даёт карточку `unknown_code`.

Дополнительно к прежним полям `status`, `code`, `name`, `function` и `evidence` каждая карточка содержит `name_ru` (строка или `null`), `description` (строка) и `source` (объект `CatalogReference` или `null`). `CatalogReference` содержит строки `kind` (`open_food_facts` для добавок, `usda` для пунктов внимания), `entry_id` (ID записи), `version` (SHA коммита справочника) и `origin` (источник импорта).

`name_ru` передаёт явную русскую локализацию записи. Если она отсутствует, клиент может показать `name`. При чтении старого снимка SQLite `name_ru` может быть `null` до повторного импорта. Назначение берётся из справочника, а расшифровка строится из названия и назначения в серверном коде. При наличии только названия расшифровка указывает, что это добавка. `code` равен `null` для известной добавки без E-кода. Код и название одной записи, например «куркумин (E100)», дают одну карточку.

У `unknown_code` поле `code` содержит нормализованный код, `evidence` — его исходное написание, `description` — «Нет расшифровки в справочнике». Для такой карточки `source`, `name_ru`, `name` и `function` равны `null`.

### Нечитаемое фото и ошибки

Если OCR завершился и читаемого состава нет, сервер заполняет `message` по статусу каталога.

| `catalog_status` | `message` | Действие клиента |
| --- | --- | --- |
| `found` | «Состав этого продукта пока недоступен в каталоге» | Кнопка «Сфотографировать состав». |
| `not_found` | «Товар пока не найден в каталоге» | Кнопка «Сфотографировать состав». |
| `not_checked` | «Не удалось прочитать состав. Сфотографируйте этикетку ещё раз» | Повторная съёмка этикетки. |

Если сбой OCR или недоступность каталога помешали получить результат при отсутствии другого читаемого источника, сервер возвращает `technical_error`. Клиент использует `error.retryable`, чтобы решить, предложить ли повторить отправку текущих фото. Ошибки `invalid_request` и `technical_error` содержат `status` и объект `error` с `code` (`string`), `message` (`string`) и `retryable` (`boolean`). Для `invalid_request` значение `retryable` равно `false`, пока клиент не исправит запрос.

## Примеры JSON

### Русский состав из Open Food Facts с подтверждёнными данными (`200`)

Пример использует контрольную SQLite-базу с синтетическим профилем овса.

```json
{
  "status": "ok",
  "catalog_status": "found",
  "product": {
    "barcode": "0123456789012",
    "name": "Овсяная смесь",
    "image_url": null
  },
  "composition": {
    "source": "catalog_text",
    "text": "Состав: овёс.",
    "ingredients": [
      {
        "name": "овёс",
        "children": []
      }
    ]
  },
  "allergen_warnings": [],
  "additives": [],
  "ingredient_profiles": [
    {
      "ingredient": "овёс",
      "profile": {
        "fdc_id": 910001,
        "dataset": "foundation_foods",
        "dataset_version": "fixture-foundation-01",
        "basis": "per_100g_ingredient",
        "nutrients": [
          {
            "name": "Fiber, total dietary",
            "amount": 9.5,
            "unit": "G"
          },
          {
            "name": "Magnesium, Mg",
            "amount": 145.0,
            "unit": "MG"
          },
          {
            "name": "Thiamin",
            "amount": 0.0,
            "unit": "MG"
          }
        ]
      }
    }
  ],
  "beneficial_components": [
    {
      "name": "клетчатка",
      "ingredient": "овёс",
      "amount": 9.5,
      "unit": "G",
      "basis": "per_100g_ingredient",
      "basis_label": "на 100 г ингредиента",
      "source": {
        "kind": "usda",
        "dataset": "foundation_foods",
        "dataset_version": "fixture-foundation-01",
        "fdc_id": 910001,
        "origin": "fixture:synthetic USDA Foundation Foods"
      },
      "properties": [
        {
          "name": "клетчатка",
          "ingredient": "овёс",
          "amount": 9.5,
          "unit": "G",
          "basis": "per_100g_ingredient",
          "basis_label": "на 100 г ингредиента",
          "source": {
            "kind": "usda",
            "dataset": "foundation_foods",
            "dataset_version": "fixture-foundation-01",
            "fdc_id": 910001,
            "origin": "fixture:synthetic USDA Foundation Foods"
          }
        },
        {
          "name": "магний",
          "ingredient": "овёс",
          "amount": 145.0,
          "unit": "MG",
          "basis": "per_100g_ingredient",
          "basis_label": "на 100 г ингредиента",
          "source": {
            "kind": "usda",
            "dataset": "foundation_foods",
            "dataset_version": "fixture-foundation-01",
            "fdc_id": 910001,
            "origin": "fixture:synthetic USDA Foundation Foods"
          }
        }
      ],
      "explanation": "овёс — клетчатка, магний"
    }
  ],
  "points_of_attention": [],
  "vitamins_and_minerals": [
    {
      "name": "магний",
      "ingredient": "овёс",
      "amount": 145.0,
      "unit": "MG",
      "basis": "per_100g_ingredient",
      "basis_label": "на 100 г ингредиента",
      "source": {
        "kind": "usda",
        "dataset": "foundation_foods",
        "dataset_version": "fixture-foundation-01",
        "fdc_id": 910001,
        "origin": "fixture:synthetic USDA Foundation Foods"
      }
    }
  ],
  "summary": {
    "source": "template",
    "text": "По данным USDA, ингредиент «овёс» содержит клетчатку и магний."
  },
  "message": null,
  "next_action": null
}
```

### Состав с фото без подтверждённых характеристик (`200`)

```json
{
  "status": "ok",
  "catalog_status": "not_found",
  "product": null,
  "composition": {
    "source": "uploaded_photo_ocr",
    "text": "Состав: яблочное пюре.",
    "ingredients": [
      {
        "name": "яблочное пюре",
        "children": []
      }
    ]
  },
  "allergen_warnings": [],
  "additives": [],
  "ingredient_profiles": [
    {
      "ingredient": "яблочное пюре",
      "profile": null
    }
  ],
  "beneficial_components": [],
  "points_of_attention": [],
  "vitamins_and_minerals": [],
  "summary": {
    "source": "template",
    "text": "Подтверждённых характеристик для пояснения недостаточно."
  },
  "message": "Товар пока не найден в каталоге",
  "next_action": null
}
```

### Карточки добавок

Фрагмент ответа `200` на условном справочнике для строки «куркумин (E100), тестовый стабилизатор, Е-9999».

```json
{
  "additives": [
    {
      "status": "known",
      "code": "E100",
      "name": "куркумин",
      "name_ru": "куркумин",
      "function": "краситель",
      "description": "«куркумин» — пищевая добавка. Назначение по справочнику: краситель.",
      "evidence": "куркумин (E100)",
      "source": {
        "kind": "open_food_facts",
        "entry_id": "en:e100",
        "version": "0000000000000000000000000000000000000001",
        "origin": "fixture:synthetic Open Food Facts full taxonomy exports"
      }
    },
    {
      "status": "known",
      "code": null,
      "name": "тестовый стабилизатор",
      "name_ru": "тестовый стабилизатор",
      "function": "стабилизатор",
      "description": "«тестовый стабилизатор» — пищевая добавка. Назначение по справочнику: стабилизатор.",
      "evidence": "тестовый стабилизатор",
      "source": {
        "kind": "open_food_facts",
        "entry_id": "en:fixture-stabiliser",
        "version": "0000000000000000000000000000000000000001",
        "origin": "fixture:synthetic Open Food Facts full taxonomy exports"
      }
    },
    {
      "status": "unknown_code",
      "code": "E9999",
      "name": null,
      "name_ru": null,
      "function": null,
      "description": "Нет расшифровки в справочнике",
      "evidence": "Е-9999",
      "source": null
    }
  ],
  "points_of_attention": []
}
```

### Возможные следы личного аллергена (`200`)

```json
{
  "status": "ok",
  "catalog_status": "not_checked",
  "product": null,
  "composition": {
    "source": "uploaded_photo_ocr",
    "text": "Состав: овсяные хлопья. Может содержать следы арахиса.",
    "ingredients": [
      {
        "name": "овсяные хлопья",
        "children": []
      }
    ]
  },
  "allergen_warnings": [
    {
      "kind": "may_contain",
      "allergen": "арахис",
      "evidence": "Может содержать следы арахиса.",
      "message": "Возможны следы арахиса"
    }
  ],
  "additives": [],
  "ingredient_profiles": [
    {
      "ingredient": "овсяные хлопья",
      "profile": null
    }
  ],
  "beneficial_components": [],
  "points_of_attention": [],
  "vitamins_and_minerals": [],
  "summary": null,
  "message": null,
  "next_action": null
}
```

### Нечитаемое фото (`200`)

```json
{
  "status": "unreadable_photo",
  "catalog_status": "not_checked",
  "product": null,
  "composition": null,
  "allergen_warnings": [],
  "additives": [],
  "ingredient_profiles": [],
  "beneficial_components": [],
  "points_of_attention": [],
  "vitamins_and_minerals": [],
  "summary": null,
  "message": "Не удалось прочитать состав. Сфотографируйте этикетку ещё раз",
  "next_action": "retake_ingredients_photo"
}
```

### OCR временно недоступен (`503`)

```json
{
  "status": "technical_error",
  "error": {
    "code": "ocr_unavailable",
    "message": "Сервис распознавания временно недоступен. Повторите отправку фото.",
    "retryable": true
  }
}
```
