# ScanBite. Результаты QA этапа 3

Проверка по [AGENTS.md](../../AGENTS.md) и разделу «Контрольный импорт» [инструкции по справочникам](../../backend/data/README.md). Запускался реальный импорт в SQLite на синтетических входных данных. Для каждого прогона использовалась временная база. Код сервера и рабочая `backend/data/scanbite.sqlite3` не изменялись.

## Контрольный импорт

Команды из корня проекта:

```bash
set -e
qa_dir="$(mktemp -d /tmp/scanbite-reference-qa.XXXXXX)"
trap 'rm -rf "$qa_dir"' EXIT
db="$qa_dir/reference.sqlite3"
manifest="backend/tests/fixtures/reference_data/manifest.json"
.venv/bin/python -B -m backend.scripts.import_reference_data --manifest "$manifest" --db "$db"
sqlite3 "$db" .dump > "$qa_dir/first.sql"
.venv/bin/python -B -m backend.scripts.import_reference_data --manifest "$manifest" --db "$db"
sqlite3 "$db" .dump > "$qa_dir/second.sql"
cmp "$qa_dir/first.sql" "$qa_dir/second.sql"
shasum -a 256 "$qa_dir/first.sql" "$qa_dir/second.sql"
sqlite3 -header -column "$db" '
    SELECT name, version, scope FROM reference_sources ORDER BY name;
    SELECT ingredient_id, dataset, fdc_id, priority, verified_by, evidence
    FROM ingredient_usda_links ORDER BY priority;
    SELECT dataset, fdc_id, n.name, amount, unit
    FROM usda_nutrient_values JOIN usda_nutrients AS n USING (dataset, nutrient_id)
    ORDER BY dataset, fdc_id, nutrient_id, record_id;
    PRAGMA integrity_check;
    PRAGMA foreign_key_check;
'
```

| Сценарий | Ожидаемый результат | Фактический результат | Статус |
| --- | --- | --- | --- |
| Два импорта одного манифеста и сравнение дампов | Оба импорта успешны, дампы совпадают побайтно, дубликатов нет. | Оба импорта завершились с кодом `0`. `cmp` вернул `0`. SHA-256 обоих дампов — `f1483a80aaf14eecbd3221509ae7e64d1db214ea77e187df0d26d10d091a8626`. В снимке 2 ингредиента, 2 добавки, 2 аллергена, 3 профиля, 6 числовых значений и 2 проверенные тестовые связи. | пройдено |
| `PRAGMA integrity_check` | Одна строка `ok`. | Получена одна строка `ok`. | пройдено |
| `PRAGMA foreign_key_check` | Нарушений внешних ключей нет. | Получено 0 строк. | пройдено |
| Версии и происхождение | Версии, происхождение и `scope` совпадают с манифестом. SHA-256 совпадает с независимо рассчитанным хешем файлов. | Все три строки сверены. Значения приведены ниже. | пройдено |

Для сверки метаданных в соединении `sqlite3` в режиме `mode=ro` выполнил `SELECT name, version, origin, sha256, scope FROM reference_sources ORDER BY name`. Сравнил поля с манифестом, а `sha256` — с SHA-256 отсортированного списка строк `имя_файла:sha256\n` для каждого каталога фикстуры.

| Источник | Версия или SHA OFF | Scope | SHA-256 артефактов |
| --- | --- | --- | --- |
| `open_food_facts` | `0000000000000000000000000000000000000001` | `fixture` | `c562c2239cd48ce1abc08d906e4c067240d1554c94d084897977519fcb95d74b` |
| `foundation_foods` | `fixture-foundation-01` | `fixture` | `073a9ea91e591d2ac477dc5de078aa42cab45446df4a290b835a269a138d9014` |
| `sr_legacy` | `fixture-sr-legacy-01` | `fixture` | `2cf1cb5fc5578b6d08b90af1e26b185924d6b962ffaf7c6054e57e730d27ad74` |

## Единицы измерения и проверенные связи

В отдельной временной базе повторил импорт того же манифеста. Для единиц сверил тройки `(record_id, amount, unit)` из `usda_nutrient_values JOIN usda_nutrients USING (dataset, nutrient_id)` со строками `food_nutrient.csv` и `nutrient.csv`. В выборку входили непустые количества для профилей типа `foundation_food` и `sr_legacy_food` из соответствующих `food.csv`. Для профилей использовал `ReferenceRepository(db)`.

| Сценарий и входные данные | Ожидаемый результат | Фактический результат | Статус |
| --- | --- | --- | --- |
| Числа и единицы в обоих наборах USDA | Все шесть числовых значений и единицы сохранены. Числовой ноль сохранён, пустое количество и значение для `sample_food` исключены. | Foundation Foods — `(10001, 9.5, G)`, `(10002, 145.0, MG)`, `(10003, 0.0, MG)`. SR Legacy — `(20001, 10.5, G)`, `(20002, 160.0, MG)`, `(20003, 0.0, G)`. Исключены `10004` с пустым количеством и `10005` для `sample_food`. | пройдено |
| Проверенная связь для овса | Поиск по «  ОВСЯНОЕ   ЗЕРНО » и «овес» находит `en:oat`. Из двух проверенных связей выбирается первая по приоритету. | Оба названия нашли `en:oat`. В SQLite сохранены `910001` (Foundation Foods, приоритет 10) и `920001` (SR Legacy, приоритет 20), с полями проверившего и основания. `find_ingredient_profile("en:oat")` вернул `910001`, версию `fixture-foundation-01`, источник `fixture:synthetic USDA Foundation Foods` и базу расчёта `per_100g_ingredient`. | пройдено |
| Ингредиент без проверенной связи | «сахар» находится как `en:sugar`. Профиль `920002` существует в SR Legacy, но строка с `verified=false` не создаёт связь. Поиск по ингредиенту возвращает `None`. | `find_ingredient("сахар")` вернул `Ingredient(off_id='en:sugar', name='сахар')`. Профиль `920002` присутствует, связей для `en:sugar` — 0, `find_ingredient_profile("en:sugar")` вернул `None`. | пройдено |

Первоначальная сверка QA попыталась преобразовать пустой `amount` и завершилась `ValueError: could not convert string to float: ''`. Вторая попытка включила запись `10005` типа `sample_food` в ожидаемые строки. После исправления критериев сравнения сверка всех шести значений завершилась с кодом `0`.

## Автоматические тесты

```bash
.venv/bin/python -B -m unittest discover -s backend/tests -p test_reference_data.py
```

Ожидался успешный прогон. Фактический результат — `Ran 4 tests in 0.024s`, `OK`, код выхода `0`. Статус — **пройдено**. Тесты включают импорт ZIP с вложенной папкой, сохранение прежнего снимка при ошибочной связи и отклонение версии `2026-10` при ожидаемой `2026-10 v2`.

В выполненных сценариях дефектов импортера, схемы и поиска профилей не обнаружено.

## Полный импорт OFF и USDA

| Сценарий | Входные данные и ожидание | Фактический результат | Статус |
| --- | --- | --- | --- |
| Полный импорт OFF | Полные `ingredients.full.json`, `additives.full.json`, `allergens.full.json` из одной сборки с подтверждённым SHA коммита. Ожидается импорт в отдельную базу со `scope=production`. | В рабочей области найдены только файлы контрольной фикстуры. | не выполнено — нет полных экспортов и подтверждённого SHA их сборки. |
| Полный импорт USDA | Подтверждённая выгрузка Foundation Foods `2026-10 v2` и SR Legacy `2018-04` в ZIP или CSV. В каждом наборе нужны `food.csv`, `nutrient.csv`, `food_nutrient.csv`. Ожидается сохранение версий и единиц полного набора. | В рабочей области найдены только контрольные CSV. Для Foundation Foods требуется подтверждение именно редакции `v2`, как указано в инструкции проекта. | не выполнено — нет полных выгрузок обеих версий. |
| Связи для полного снимка | Для проверки выбора реального профиля нужен CSV проверенных связей с каноническими ID OFF, SHA сборки, версией USDA, `fdc_id`, точным описанием записи, именем проверившего и основанием проверки. | Найдены только синтетические связи из фикстуры. | не выполнено — нет проверенных связей для полных выгрузок. |
