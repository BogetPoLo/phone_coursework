# Проверяемая выборка добавок

Покрытие — восемь записей E100, E412, E452, E452(i), E501, E501(i), E536, E621. Полного справочника ингредиентов, аллергенов и USDA в этой выборке нет. Связи с USDA отсутствуют. Пустые файлы ингредиентов и аллергенов заданы явно.

Названия ru/en и назначения вручную выбраны из [таксономии Open Food Facts](https://github.com/openfoodfacts/openfoodfacts-server/blob/6c1acdfe362139bf0c57e5b18d8de324cbb6de55/taxonomies/additives.txt). SHA коммита получен через GitHub API, blob additives.txt — `f7f2d6be438b1ff36e780dbaba7df0feb60557c7`. Классы получены через GitHub API из additives_classes.txt того же коммита, blob `d180f10280310fdf4080d6dc7ad883ecfcaeee88`. Названия и назначения сверены с доступным текстом официальной таксономии. Прямое скачивание полного файла из Python-окружения заблокировано DNS. Манифест дополнительно фиксирует SHA-256 подготовленных JSON.

Для E536 в доступной записи нет назначения. Для E501 и E452(i) нет русской локализации. Эти пробелы сохраняются в ответе. Для E621 подтверждён класс flavour-enhancer. Показатели упаковки и предположения о безопасности в выборку не включены.

Импорт из корня проекта выполняется в транзакции. USDA можно импортировать позже через полный манифест с согласованными версиями. Данные fixture не смешиваются с production.

```bash
.venv/bin/python -B -m backend.scripts.import_reference_data \
  --manifest backend/data/off-label-subset/manifest.json \
  --db backend/data/scanbite.sqlite3
```

Open Food Facts публикует данные под ODbL. [Условия использования](https://world.openfoodfacts.org/terms-of-use)
