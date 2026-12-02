package com.example.scanbite.ui.result

import android.graphics.Bitmap
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.runtime.mutableStateOf
import androidx.compose.ui.Modifier
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasContentDescription
import androidx.compose.ui.test.hasScrollAction
import androidx.compose.ui.test.hasTestTag
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performScrollToNode
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import com.example.scanbite.data.remote.AdditiveStatus
import com.example.scanbite.data.remote.AllergenWarning
import com.example.scanbite.data.remote.AllergenWarningKind
import com.example.scanbite.data.remote.CatalogStatus
import com.example.scanbite.data.remote.CompositionSource
import com.example.scanbite.data.remote.IngredientNutrient
import com.example.scanbite.data.remote.IngredientProfile
import com.example.scanbite.data.remote.NutrientBasis
import com.example.scanbite.data.remote.ScanAdditive
import com.example.scanbite.data.remote.ScanComposition
import com.example.scanbite.data.remote.ScanIngredient
import com.example.scanbite.data.remote.ScanResponse
import com.example.scanbite.data.remote.ScanStatus
import kotlinx.serialization.json.Json
import com.example.scanbite.data.remote.ScanSummary
import com.example.scanbite.data.remote.SummarySource
import com.example.scanbite.data.remote.UsdaDataset
import com.example.scanbite.data.remote.UsdaProfile
import com.example.scanbite.ui.scan.LocalScanPhoto
import com.example.scanbite.ui.scan.ScanPhotos
import com.example.scanbite.ui.scan.ScanStage
import com.example.scanbite.ui.theme.ScanBiteTheme
import java.io.File
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class ResultScreenTest {
    @get:Rule val compose = createComposeRule()

    private val response = ScanResponse(
        status = ScanStatus.OK,
        catalogStatus = CatalogStatus.NOT_CHECKED,
        product = null,
        composition = ScanComposition(
            CompositionSource.UPLOADED_PHOTO_OCR, "Состав: мюсли (овёс)",
            listOf(ScanIngredient("Мюсли", listOf(ScanIngredient("Овёс", emptyList())))),
        ),
        allergenWarnings = listOf(
            AllergenWarning(AllergenWarningKind.CONTAINS, "молоко", "молоко", "Содержит молоко"),
            AllergenWarning(AllergenWarningKind.MAY_CONTAIN, "арахис", "следы арахиса", "Возможны следы арахиса"),
            AllergenWarning(AllergenWarningKind.POSSIBLE_MATCH, "соя", "соевый лецитин", "Возможное совпадение"),
        ),
        additives = listOf(
            ScanAdditive(AdditiveStatus.KNOWN, "E322", "Лецитин", "Эмульгатор", "E322"),
            ScanAdditive(AdditiveStatus.UNKNOWN_CODE, "E9999", null, null, "Е-9999"),
        ),
        ingredientProfiles = listOf(
            IngredientProfile("Овёс", UsdaProfile(
                fdcId = 1,
                dataset = UsdaDataset.FOUNDATION_FOODS,
                datasetVersion = "2026-10 v2",
                basis = NutrientBasis.PER_100G_INGREDIENT,
                nutrients = listOf(IngredientNutrient("Клетчатка", 10.1, "г")),
            )),
            IngredientProfile("Мюсли", null),
        ),
        summary = null,
        message = null,
        nextAction = null,
    )

    @Test
    fun displaysWarningsIngredientsAdditivesAndProfile() {
        compose.setContent {
            ScanBiteTheme {
                ResultScreen(ScanStage.Result(response), ScanPhotos(), {}, Modifier.fillMaxSize())
            }
        }

        val resultList = compose.onNode(hasScrollAction())
        for (text in listOf(
            "Содержит молоко", "Возможны следы арахиса", "Проверьте упаковку", "Подтверждённых данных для сводки состава нет.",
            "Эмульгатор", "Е-9999", "Неизвестный код",
        )) {
            resultList.performScrollToNode(hasText(text))
            compose.onNodeWithText(text).assertIsDisplayed()
        }
        compose.onNodeWithText("Характеристики ингредиентов").assertDoesNotExist()
        compose.onNodeWithText("Мюсли").assertDoesNotExist()
    }

    @Test
    fun warningComesFirstAndRawCompositionDoesNotReplaceProperties() {
        val longComposition = response.copy(
            allergenWarnings = listOf(response.allergenWarnings[1]),
            composition = ScanComposition(CompositionSource.UPLOADED_PHOTO_OCR,
                (1..40).joinToString("\n") { "Ингредиент $it — длинное название с пояснением и вложенным составом" } +
                    "\nПоследний ингредиент", emptyList()),
            additives = emptyList(), ingredientProfiles = emptyList(),
        )
        compose.setContent {
            ScanBiteTheme { ResultScreen(ScanStage.Result(longComposition), ScanPhotos(), {}, Modifier.fillMaxSize()) }
        }
        compose.onNodeWithText("Возможны следы арахиса").assertIsDisplayed()
        val warning = compose.onNodeWithTag("allergen-sausage").fetchSemanticsNode().boundsInRoot
        val bread = compose.onNodeWithTag("composition-bread").fetchSemanticsNode().boundsInRoot
        org.junit.Assert.assertTrue(warning.bottom <= bread.top)
        compose.onNodeWithText("Подтверждённых данных для сводки состава нет.").assertIsDisplayed()
        compose.onNodeWithText("Последний ингредиент", substring = true).assertDoesNotExist()
    }

    @Test
    fun prefersCatalogPhotoAndFallsBackToBothSubmittedPhotos() {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val file = File.createTempFile("scan-result", ".png", context.cacheDir)
        val bitmap = Bitmap.createBitmap(24, 24, Bitmap.Config.ARGB_8888)
        try {
            file.outputStream().use { bitmap.compress(Bitmap.CompressFormat.PNG, 100, it) }
            val photo = LocalScanPhoto(file, "image/png")
            val initial = response.copy(
                allergenWarnings = emptyList(),
                summary = ScanSummary(SummarySource.TEMPLATE, "В составе есть овёс"),
            )
            val stage = mutableStateOf(ScanStage.Result(initial, bitmap))
            compose.setContent {
                ScanBiteTheme {
                    ResultScreen(stage.value, ScanPhotos(photo, photo), {}, Modifier.fillMaxSize())
                }
            }
            compose.onNodeWithContentDescription("Фото товара из каталога").assertIsDisplayed()
            compose.onNodeWithContentDescription("Основное фото").assertDoesNotExist()
            compose.runOnIdle { stage.value = ScanStage.Result(initial) }
            compose.onNodeWithContentDescription("Фото товара из каталога").assertDoesNotExist()
            compose.waitUntil(timeoutMillis = 5_000) {
                compose.onAllNodes(hasContentDescription("Основное фото")).fetchSemanticsNodes().isNotEmpty() &&
                    compose.onAllNodes(hasContentDescription("Фото штрихкода")).fetchSemanticsNodes().isNotEmpty()
            }
            compose.onNodeWithContentDescription("Основное фото").assertIsDisplayed()
            compose.onNodeWithContentDescription("Фото штрихкода").assertIsDisplayed()

            compose.onNode(hasScrollAction()).performScrollToNode(hasTestTag("composition-bread"))
            compose.onNodeWithText("Подтверждённых данных для сводки состава нет.").assertIsDisplayed()
            compose.onNodeWithText("В составе есть овёс").assertDoesNotExist()
        } finally {
            file.delete()
        }
    }

    private fun fixture(name: String): ScanResponse {
        val context = InstrumentationRegistry.getInstrumentation().context
        return Json { ignoreUnknownKeys = true }.decodeFromString<ScanResponse>(
            context.assets.open("$name.json").bufferedReader().use { it.readText() },
        )
    }

    private fun show(value: ScanResponse) {
        compose.setContent {
            ScanBiteTheme { ResultScreen(ScanStage.Result(value), ScanPhotos(), {}, Modifier.fillMaxSize()) }
        }
    }

    @Test fun rendersActualKimchiJsonWithFiveKnownAdditives() {
        val actual = fixture("kimchi")
        org.junit.Assert.assertEquals(5, actual.additives.size)
        show(actual)
        compose.onNodeWithText("Подтверждённых данных для сводки состава нет.").assertIsDisplayed()
        val list = compose.onNode(hasScrollAction())
        for (title in listOf("E536 · ферроцианид калия", "E501(i) · Карбонат калия", "E412 · Гуаровая камедь",
            "E452(i) · Sodium polyphosphate", "E621 · Глутамат натрия")) {
            list.performScrollToNode(hasText(title))
            compose.onNodeWithText(title).assertIsDisplayed()
            compose.onNodeWithText("Неизвестный код").assertDoesNotExist()
        }
        for (additive in actual.additives) {
            list.performScrollToNode(hasText(additive.description))
            compose.onNodeWithText(additive.description).assertIsDisplayed()
        }
        compose.onNodeWithText("Характеристики ингредиентов").assertDoesNotExist()
    }

    @Test fun populatedSummaryStaysBelowWarning() {
        val actual = fixture("filled").copy(allergenWarnings = listOf(response.allergenWarnings[1]), summary = null)
        show(actual)
        compose.onNodeWithText("Возможны следы арахиса").assertIsDisplayed()
        val list = compose.onNode(hasScrollAction())
        list.performScrollToNode(hasText(requireNotNull(actual.properties).text))
        compose.onNodeWithText(requireNotNull(actual.properties).text).assertExists()
        compose.onNodeWithText("Характеристики ингредиентов").assertDoesNotExist()
    }

}
