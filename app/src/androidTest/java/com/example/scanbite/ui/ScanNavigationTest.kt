package com.example.scanbite.ui

import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performTouchInput
import androidx.compose.ui.test.doubleClick
import androidx.test.ext.junit.runners.AndroidJUnit4
import com.example.scanbite.MainActivity
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class ScanNavigationTest {
    @get:Rule val compose = createAndroidComposeRule<MainActivity>()

    @Test
    fun opensInlineAllergenInputWithDoubleTap() {
        compose.onNodeWithContentDescription("Личные аллергены. Два тапа по сыру — добавить аллерген")
            .performTouchInput { doubleClick(position = androidx.compose.ui.geometry.Offset(width - 3f, height / 2f)) }
        compose.onNodeWithText("Аллерген").assertIsDisplayed()
        compose.onNodeWithText("Готово").performClick()
        compose.onNodeWithContentDescription("Распознать состав или штрихкод").assertIsDisplayed()
    }

    @Test
    fun barcodeModeOffersCameraAndGalleryWithoutRequiringIngredientsPhoto() {
        compose.onNodeWithContentDescription("Распознать состав или штрихкод").performClick()
        compose.onNodeWithText("Штрихкод").performClick()
        compose.onNodeWithText("Фото штрихкода").assertIsDisplayed()
        compose.onNodeWithText("Камера").assertIsDisplayed()
        compose.onNodeWithText("Галерея").assertIsDisplayed()
        compose.onNodeWithText("Отправить").assertIsNotEnabled()
    }
}
