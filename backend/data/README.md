# Справочники ScanBite

Импорт запускается из корня проекта в Python 3.13.

```bash
.venv/bin/python -B -m backend.scripts.import_reference_data \
  --manifest /path/to/manifest.json --db backend/data/scanbite.sqlite3
```

Манифест задаёт единый снимок справочников и список проверенных связей. Успешный импорт заменяет снимок в одной транзакции. При ошибке остаётся предыдущий снимок. Пути отсчитываются от файла манифеста, также можно указать абсолютные пути. `sha256` можно задать для проверки содержимого. Импортер всегда записывает вычисленный SHA-256 в SQLite. Для ZIP это хеш архива, для каталога — хеш отсортированного списка строк `имя_файла:sha256` с переводом строки после каждой.

```json
{
  "scope": "production",
  "open_food_facts": {
    "sha": "<40 символов SHA коммита сборки>",
    "path": "off",
    "origin": "https://github.com/openfoodfacts/openfoodfacts-server/commit/<SHA>"
  },
  "usda": {
    "foundation_foods": {
      "version": "2026-10 v2",
      "path": "<проверенный ZIP v2 или каталог CSV>",
      "origin": "<официальный источник подтверждённой версии v2>"
    },
    "sr_legacy": {
      "version": "2018-04",
      "path": "FoodData_Central_sr_legacy_food_csv_2018-04.zip",
      "origin": "https://fdc.nal.usda.gov/fdc-datasets/FoodData_Central_sr_legacy_food_csv_2018-04.zip"
    }
  },
  "verified_links": "verified_links.csv"
}
```

- Open Food Facts. Укажите каталог с `ingredients.full.json`, `additives.full.json` и `allergens.full.json`, полученными из одной сборки с известным SHA. Если есть `additives_classes.full.json` из той же сборки, импорт использует названия классов из него. Ключи экспорта используются как канонические ID. SHA указывает поставщик экспорта. Хеш файлов фиксирует фактически прочитанные артефакты. [Сборка таксономий Open Food Facts](https://openfoodfacts.github.io/openfoodfacts-server/dev/explain-taxonomy-build-cache/)
- USDA. Нужны `food.csv`, `nutrient.csv` и `food_nutrient.csv` из каждой выгрузки. Архивы читаются напрямую, включая ZIP с вложенной папкой. Значения и единицы импортируются в исходном виде на 100 г ингредиента. Релизы удостоверяются по источнику до заполнения манифеста. На странице USDA октябрьская выгрузка Foundation Foods за 2026 год указана без пометки `v2`. [Выгрузки USDA](https://fdc.nal.usda.gov/download-datasets/) · [Описание полей USDA](https://fdc.nal.usda.gov/portal-data/external/dataDictionary)
- Связи. Поле `verified_links` можно опустить, если для этого снимка нет проверенных связей. CSV с `verified=true` связывает канонический ID OFF с конкретным `fdc_id` в конкретной версии USDA. Сверьте название, форму и обработку продукта с описанием записи USDA. В строке нужны SHA OFF, версия USDA, точное описание USDA, имя проверившего и основание проверки. Формат заголовка есть в [контрольном CSV](../tests/fixtures/reference_data/verified_links.csv). Меньший `priority` идёт первым. При равном приоритете используется порядок по набору данных и `fdc_id`.

## Контрольный импорт

Из корня проекта:

```bash
qa_dir="$(mktemp -d /tmp/scanbite-reference-qa.XXXXXX)"
db="$qa_dir/reference.sqlite3"
manifest="backend/tests/fixtures/reference_data/manifest.json"
.venv/bin/python -B -m backend.scripts.import_reference_data --manifest "$manifest" --db "$db" &&
sqlite3 "$db" .dump > "$qa_dir/first.sql" &&
.venv/bin/python -B -m backend.scripts.import_reference_data --manifest "$manifest" --db "$db" &&
sqlite3 "$db" .dump > "$qa_dir/second.sql" &&
cmp "$qa_dir/first.sql" "$qa_dir/second.sql" &&
sqlite3 -header -column "$db" '
    SELECT name, version, scope FROM reference_sources ORDER BY name;
    SELECT ingredient_id, dataset, fdc_id, priority FROM ingredient_usda_links ORDER BY priority;
    PRAGMA integrity_check;
    PRAGMA foreign_key_check;
'
```

Оба дампа совпадают. В снимке 2 ингредиента, 2 добавки, 2 аллергена, 3 профиля, 6 числовых значений и 2 проверенные тестовые связи. SQLite возвращает `ok` для `integrity_check` и пустой результат для `foreign_key_check`. Версии синтетического набора — OFF `0000000000000000000000000000000000000001`, `fixture-foundation-01`, `fixture-sr-legacy-01`.
