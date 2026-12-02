# ScanBite. QA Android-этапа 2

Критерии сверены с [AGENTS.md](../../AGENTS.md) и [контрактом сканирования](../scan-api.md). Отдельный блок «Передача QA» для этого этапа в сообщении и документации проекта не найден. Проверены существующие компоненты и тесты. Код приложения и сервера не изменялся.

## Команды и среда

| Проверка и команда из корня проекта | Ожидаемый результат | Фактический результат | Статус |
| --- | --- | --- | --- |
| `./gradlew --offline --no-daemon :app:testDebugUnitTest` | Штатные JVM-тесты запускаются. | Код выхода `1` до тестов. `java.io.FileNotFoundException: /Users/vladislav/.gradle/wrapper/dists/gradle-9.6.0-bin/42k10rwplmzkhuboz9kdazi7s/gradle-9.6.0-bin.zip.lck (Operation not permitted)`. | не выполнено — среда запретила доступ к файлу блокировки. |
| Установленный Gradle с временным `GRADLE_USER_HOME`, команды ниже | Запускаются модульные и инструментальные тесты. | Код выхода `1` до тестов. `Could not create service of type FileLockContentionHandler using BasicGlobalScopeServices.createFileLockContentionHandler().` Причина — `java.net.SocketException: Operation not permitted`. | не выполнено — среда блокирует сокет Gradle. |
| `"$HOME/Library/Android/sdk/platform-tools/adb" devices -l` | ADB возвращает список доступных устройств. | Код выхода `1`. `could not install *smartsocket* listener: Operation not permitted`. | не выполнено — ADB не смог запустить свой сервер. |
| `/bin/zsh /tmp/scanbite-qa-android02.NQH2XT/compile.sh` | Изолированный JVM-прогон `ScanViewModelTest` проходит. | `JUnit version 4.13.2`, `OK (5 tests)`, `Time: 0,096`, код выхода `0`. | пройдено |
| Дополнительный JVM-прогон `ExtraQaKt`, команды ниже | Зафиксировать порядок чтения штрихкода и отправки, повтор и размер сериализованного multipart. | Три сценария порядка и повтора прошли. Проверка размера воспроизвела QA-ANDROID-02-01. | пройдено для порядка и повтора. Проверка размера — ошибка. |

```bash
qa_home=$(mktemp -d /tmp/scanbite-qa-android02-gradle.XXXXXX)
dist=$(find "$HOME/.gradle/wrapper/dists/gradle-9.6.0-bin" -type f -path '*/bin/gradle' -print -quit)
GRADLE_USER_HOME="$qa_home" "$dist" --offline --no-daemon :app:testDebugUnitTest :app:connectedDebugAndroidTest
```

JVM-прогон собрал текущий код и штатный [ScanViewModelTest](../../app/src/test/java/com/example/scanbite/ui/scan/ScanViewModelTest.kt) компилятором Android Studio вне Gradle. Использовались локальные библиотеки, временные заглушки DataStore, ML Kit, Retrofit и `BuildConfig`. В сценариях ViewModel чтение штрихкода, чтение аллергенов, подготовка фото и сеть подменены через конструктор. Для измерения multipart использован настоящий OkHttp. Ни FastAPI, ни отдельный тестовый HTTP-сервер на этом этапе не запускались.

```bash
qa_dir=/tmp/scanbite-qa-android02.NQH2XT
qa_cp=$(cat "$qa_dir/classpath")
kotlinc="/Applications/Android Studio.app/Contents/plugins/Kotlin/kotlinc/bin/kotlinc"
"$kotlinc" -jvm-target 11 -cp "$qa_dir/check.jar:$qa_cp" \
  -Xfriend-paths="$qa_dir/check.jar" -d "$qa_dir/extra.jar" "$qa_dir/ExtraQa.kt"
java -cp "$qa_dir/extra.jar:$qa_dir/check.jar:$qa_cp" com.example.scanbite.ui.scan.ExtraQaKt
```

## Проверенные сценарии

| Сценарий и вход | Ожидаемый результат | Фактический результат | Статус |
| --- | --- | --- | --- |
| Код найден на основном фото `label.jpg`. Дополнительно выбрано `barcode.jpg`. | Сканирование до отправки. Отдельное фото не требуется для считывания. | Журнал до первой отправки — `read:label.jpg → allergens → send`. В запросе оба файла и строка `0123456789012`. | пройдено с подменой сканера |
| Код найден только на отдельном фото. | Сначала сканируется основной снимок, затем отдельный. Код передаётся с ведущим нулём. | `read:label.jpg → read:barcode.jpg → allergens → send`. В `ScanSubmission.barcode` ровно `0123456789012`. | пройдено с подменой сканера |
| Ни на одном фото нет кода. | Оба фото передаются, `barcode=null`. | Сканер вызван для обоих файлов до `send`. Один запрос содержит оба исходных файла, код равен `null`. Отсутствие части `barcode` на уровне multipart уже подтверждено на Android-этапе 1. [Отчёт этапа 1](android-01.md) | пройдено с подменой сканера |
| Двойное нажатие «Отправить» при незавершённом запросе. | Одно обращение, состояние `Loading`. Без основного фото запросов нет. | После выбора только `barcode.jpg` отправок 0. После выбора обоих файлов два вызова `submit()` дали одну отправку. | пройдено с подменой сети |
| Повтор после `NetworkError` и повторяемого `503`. | Повтор использует те же файлы, код и список аллергенов. Двойное нажатие не дублирует попытку. Для `422 retryable=false` повтор не отправляется. | Два вызова `retry()` дали одну дополнительную отправку. В сетевом сценарии оба раза передан тот же экземпляр `ScanSubmission`, чтение фото и аллергенов не повторилось. Исходный список «арахис» сохранился, хотя подмена хранилища уже возвращала «молоко». Тест перехода `503 → 422` прошёл, после `422` третьей отправки не было. | пройдено с подменой сети |
| `unreadable_photo` и замена основного фото. | Переход в `Retake`. Основной файл заменяется, отдельный файл штрихкода сохраняется. | Получено `ScanStage.Retake(response)`. После выбора `reshoot.jpg` отправка доступна, старое основное фото удалено, `barcode.png` сохранён. | пройдено на ViewModel |
| Аллергены после перезапуска. Добавить «арахис» и «молоко», закрыть и заново открыть приложение. | Прежний список загружается из файла DataStore. | По коду используется `preferencesDataStore(name = "allergens")`. Штатный инструментальный тест закрывает и заново создаёт хранилище на одном файле, проверяет добавление, нормализацию и удаление. Фактическое чтение файла DataStore на Android не выполнено. [AllergenStoreTest](../../app/src/androidTest/java/com/example/scanbite/data/preferences/AllergenStoreTest.kt) | не выполнено — инструментальный прогон блокирован Gradle и ADB |

## QA-ANDROID-02-01. Multipart может превысить серверный лимит при двух допустимых файлах

**Статус — ошибка.** Лимит контракта — 40 МиБ на всё тело multipart. ViewModel проверяет сумму размеров файлов.

1. Передать в ViewModel через подготовку фото два файла JPEG-размеров `20 971 520` и `20 971 519` байт. В JVM-прогоне это временные файлы требуемых размеров, декодирование подменено.
2. Проверить `state.canSubmit`. Собрать тело штатным `buildScanRequest` для двух частей `photo.jpg`, пустого списка аллергенов и отсутствующего штрихкода. Измерить `MultipartBody.contentLength()`.

**Ожидаемый результат.** Клиент разрешает отправку, только если итоговое тело укладывается в 40 МиБ, либо показывает ограничение размера до отправки.

**Фактический результат.** `canSubmit=true`. Сумма размеров файлов — `41 943 039` байт, итоговое тело — `41 943 573` байта при лимите `41 943 040`. Серверный контракт для такого тела предусматривает `422 invalid_request`. В этом прогоне запрос не отправлялся, зафиксирован размер сформированного тела.

## Повторная проверка QA-ANDROID-02-01

Предел из контракта — `41 943 040` байт на всё тело multipart. Повторный прогон связал текущие `ScanViewModel` и `ScanClient` с настоящим OkHttp и тестовой реализацией `ScanApi`. Она считает обращения и сериализует разрешённое тело в счётчик байтов. Декодирование изображений подменено. Входные файлы имеют те же размеры, что в исходном воспроизведении.

| Проверка и вход | Ожидаемый результат | Фактический результат | Статус |
| --- | --- | --- | --- |
| Исходные два файла, `20 971 520` и `20 971 519` байт, `allergens=[]`, без штрихкода. Нажать «Отправить». | Итоговое тело больше лимита. Клиент отклоняет его до вызова API, ViewModel выдаёт сообщение на русском. | `MultipartBody.contentLength() = 41 943 573` байта. Результат `RequestTooLarge`, вызовов `ScanApi.scan` — **0**. `ScanStage.Error` содержит «Размер запроса превышает 40 МиБ. Замените одно из фото на снимок меньшего размера.» | пройдено |
| На том же ViewModel выбрать «Изменить фото», заменить второй файл на `20 970 495` байт и отправить. | Основной файл сохранён. Допустимое тело передано в API ровно один раз. | Основной файл сохранён, прежнее второе фото удалено. Сериализовано `41 942 549` байт, что совпало с `contentLength()`. Вызовов `ScanApi.scan` — **1**. Тестовая реализация завершила вызов после записи тела. | пройдено |
| Ровно `41 943 040` байт и на один байт больше, со штрихкодом и кириллицей в `allergens`. | Тело на пределе передаётся, тело сверх предела отклоняется до API. | Штатный тест `includesBarcodeAndUtf8AllergensAndAllowsExactLimit` подтвердил обе ветки, включая совпадение длины с количеством сериализованных байтов. | пройдено |

### Команды и результаты тестов

```bash
./gradlew --offline --no-daemon :app:testDebugUnitTest --tests '*ScanRequestSizeTest' --tests '*ScanViewModelTest'
qa_home=$(mktemp -d /tmp/scanbite-qa-android02-recheck-gradle.XXXXXX)
dist=$(find "$HOME/.gradle/wrapper/dists/gradle-9.6.0-bin" -type f -path '*/bin/gradle' -print -quit)
GRADLE_USER_HOME="$qa_home" "$dist" --offline --no-daemon :app:testDebugUnitTest \
  --tests '*ScanRequestSizeTest' --tests '*ScanViewModelTest'
```

Ожидался запуск обоих классов. Через wrapper получен код `1` и `java.io.FileNotFoundException` для `gradle-9.6.0-bin.zip.lck (Operation not permitted)`. С временным `GRADLE_USER_HOME` получен код `1` до тестов: `Could not create service of type FileLockContentionHandler using BasicGlobalScopeServices.createFileLockContentionHandler().`, причина — `java.net.SocketException: Operation not permitted`. Статус Gradle-прогона — **не выполнено**.

Использован изолированный JVM-прогон из этого отчёта. Текущие исходники собраны заново командой `compile.sh` в новом временном каталоге с теми же заглушками Android-зависимостей. Дополнительный сценарий с обоими исходными файлами и заменой находится во временном `Recheck.kt`.

```bash
qa_dir=/tmp/scanbite-qa-android02-recheck.SspLEX
/bin/zsh "$qa_dir/compile.sh"
qa_cp=$(cat "$qa_dir/classpath")
java -cp "$qa_dir/check.jar:$qa_cp" org.junit.runner.JUnitCore \
  com.example.scanbite.data.remote.ScanRequestSizeTest \
  com.example.scanbite.ui.scan.ScanViewModelTest
java -cp "$qa_dir/check.jar:$qa_cp" com.example.scanbite.ui.scan.RecheckKt
```

Ожидалось прохождение обоих классов и дополнительного сценария. Фактически `OK (8 tests)`, из них 2 теста `ScanRequestSizeTest` и 6 тестов `ScanViewModelTest`. Дополнительный сценарий подтвердил 0 обращений до замены и 1 после неё. Код выхода `0`. Статус — **пройдено**.

### Устройство и эмулятор

`"$HOME/Library/Android/sdk/platform-tools/adb" devices -l` завершился ошибкой `could not install *smartsocket* listener: Operation not permitted`. Экран и TCP-отправка на устройстве или эмуляторе — **не выполнено**. По коду `ScanScreen` показывает сообщение из `ScanStage.Error` и кнопку «Изменить фото». Фактическое состояние ViewModel и граница вызова API подтверждены в JVM.

**Итоговый статус QA-ANDROID-02-01 — исправлен.** Исходное тело блокируется клиентом до API, а замена одного снимка позволяет передать допустимое тело в API.

## Проверки на устройстве для Android-этапа 4

По коду камера и системная галерея подключены в обеих позициях фото, в том числе для пересъёмки основного снимка. Фактическое поведение интерфейса и сервисов устройства остаётся **не выполнено** из-за недоступности ADB.

1. Установить сборку и проверить CameraX и системную галерею для обеих позиций, выдачу и отказ разрешения камеры, отмену выбора.
2. Проверить настоящее считывание ML Kit на основном и отдельном кадре с кодом, начинающимся с нуля. Сверить фактический запрос и повторить с этикеткой без кода.
3. Добавить «арахис» и «молоко», принудительно остановить приложение и открыть снова. Сверить список на экране и в следующем запросе. Запустить `AllergenStoreTest` с реальным DataStore.
4. Проверить реальный запрос к FastAPI, вернуть `503` или оборвать соединение. Дважды нажать «Повторить отправку» и сверить число обращений, байты обоих файлов и поля запроса.
5. Получить `unreadable_photo`, открыть пересъёмку камерой и отдельно через галерею. Проверить сообщение, замену только основного файла и отсутствие экрана правки OCR.
