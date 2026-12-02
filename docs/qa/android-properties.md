# Передача QA. Свойства на экране результата

Исторический отчёт о прежнем формате списков. Актуальная проверка `properties.source/text`: [android-scan-result.md](android-scan-result.md).

## Формат и путь данных

Контракт содержит два массива категорий `beneficial_components` и `points_of_attention`. Свойства находятся во вложенных `beneficial_components[].properties[]` и `points_of_attention[].properties[]`. Общего корневого поля properties текущий контракт не предусматривает.

Android-модели NutrientFact и AttentionPoint теперь декодируют properties со значением по умолчанию emptyList(). ScanClient сохраняет ответ в прежнем ScanResult.Success. ScanViewModel передаёт его в ScanStage.Result, где формируются списки properties.beneficial и properties.notBeneficial. Новый слой репозитория не вводился, используется существующий сетевой клиент и состояние.

Названия берутся из properties[].name. Внутри каждой категории удаляются пустые названия и повторы без учёта регистра и лишних пробелов. Сохраняются порядок первого появления и первое написание. Семантические синонимы разных названий автоматически не объединяются. Категория берётся из ответа сервера.

В существующем BreadPanel показываются заголовки «Полезные» и «Не полезные» для непустых категорий. При отсутствии обеих показывается «Нет данных о свойствах состава». Поля composition.text, старое имя карточки и summary не используются для заполнения этих списков. Предупреждения contains, may_contain и possible_match продолжают отображаться прежним красным SausagePanel перед хлебом. Данные источников и измерений сохранены в DTO.

## Фактический ответ FastAPI

В момент проверки работающий TCP-сервер не найден. `curl --noproxy '*' -sS --max-time 3 http://127.0.0.1:8011/health` вернул `curl: (7) Failed to connect`. Поэтому запрос с Android на устройство не выполнен.

Независимо проверен настоящий POST /api/v1/scan через Uvicorn H11/socketpair, PaddleOCR 3.7.0 и штатную `backend/data/scanbite.sqlite3`. Использован контрольный синтетический PNG `docs/qa/fixtures/ocr-ru-synthetic.png`, пустой список аллергенов и отсутствие штрихкода. Получен HTTP 200. [Полный обезличенный ответ](fixtures/android-properties-response.json).

Фрагмент фактического ответа:

```json
{
  "status": "ok",
  "catalog_status": "not_checked",
  "beneficial_components": [],
  "points_of_attention": [],
  "vitamins_and_minerals": [],
  "summary": {
    "source": "template",
    "text": "Подтверждённых характеристик для пояснения недостаточно."
  }
}
```

В этом результате нет карточек с properties. Штатная SQLite содержит ограниченную выборку добавок без профилей USDA и проверенных производственных связей. Backend-server требуется подготовить справочные профили и проверенные связи для распознанных ингредиентов, затем подтвердить непустые вложенные properties реальным POST. Новый корневой ключ для Android не требуется. Серверная схема и контрольный пример уже предусматривают вложенные свойства.

## Фактические проверки

| Сценарий | Результат |
| --- | --- |
| Обе категории, два ингредиента с повтором «пищевые волокна» | Декодирование через ScanClient прошло. В состоянии полезные `[пищевые волокна, белок, калий]`, не полезные `[насыщенные жиры]`. Порядок сохранён. |
| Только полезные или только пункты внимания | Вторая категория пустая. Проверены оба варианта. |
| properties=[] или ключ отсутствует | Оба списка пустые. Непустые composition и summary не подменяют свойства. |
| Свойства и предупреждения об аллергене | Свойства сохраняются, сообщения «Содержит молоко» и «Возможны следы арахиса» проходят через DTO. |
| Передача в ScanViewModel | Ответ с properties дошёл до ScanStage.Result и общих списков. |

Прямая компиляция Kotlin 2.2.10 с Compose/Serialization-плагинами 2.2.10 выполнила проверку исходников приложения, JVM-тестов и androidTest. JUnitCore выполнил 32 теста, OK. Фикстуры свойств находятся в `app/src/test/resources/scan-properties/`. Эти данные синтетические и проверяют формат и отображаемые списки.

UI-тесты подготовлены для двух категорий, одной категории, отсутствующих свойств и положения красного предупреждения перед хлебом. На устройстве они не запускались. ADB завершился с `could not install *smartsocket* listener: Operation not permitted`.

Попытка Gradle-сборки выполнена командой:

```bash
JAVA_HOME='/Applications/Android Studio.app/Contents/jbr/Contents/Home' \
GRADLE_USER_HOME=/private/tmp/scanbite-gradle.0ZX5fR \
./gradlew --offline --no-daemon :app:testDebugUnitTest :app:assembleDebug :app:assembleDebugAndroidTest
```

Она остановилась до выполнения задач с `Could not create service of type FileLockContentionHandler` и `java.net.SocketException: Operation not permitted`. Debug APK не пересобран. Прямая компиляция и JVM-прогон не подтверждают визуальный прогон на устройстве.

## Повторный прогон

На машине с доступными Gradle и ADB из корня проекта:

```bash
export JAVA_HOME='/Applications/Android Studio.app/Contents/jbr/Contents/Home'
./gradlew :app:testDebugUnitTest :app:assembleDebug :app:assembleDebugAndroidTest
./gradlew :app:connectedDebugAndroidTest \
  -Pandroid.testInstrumentationRunnerArguments.class=com.example.scanbite.ui.result.ResultScreenTest
```

После запуска FastAPI соберите приложение с адресом сервера, например `./gradlew :app:installDebug -PscanApiBaseUrl=http://10.0.2.2:8011/`. Отправьте фото состава. При нынешней базе ожидается сообщение о нехватке данных. Для положительного сквозного прогона потребуется база с подтверждёнными свойствами или явно обозначенный тестовый ответ из фиксированных сценариев.

## Изменённые файлы

- `app/src/main/java/com/example/scanbite/data/remote/ScanResponse.kt`
- `app/src/main/java/com/example/scanbite/ui/scan/ScanViewModel.kt`
- `app/src/main/java/com/example/scanbite/ui/result/CompositionProperties.kt`
- `app/src/main/java/com/example/scanbite/ui/result/ResultScreen.kt`
- `app/src/test/java/com/example/scanbite/ui/result/CompositionPropertiesTest.kt`
- `app/src/test/java/com/example/scanbite/ui/scan/ScanViewModelTest.kt`
- `app/src/test/resources/scan-properties/*.json`
- `app/src/androidTest/java/com/example/scanbite/ui/result/ResultScreenTest.kt`
- Этот отчёт и `docs/qa/fixtures/android-properties-response.json`.
