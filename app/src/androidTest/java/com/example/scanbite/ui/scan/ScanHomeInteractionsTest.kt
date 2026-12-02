package com.example.scanbite.ui.scan

import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.ime
import androidx.compose.runtime.SideEffect
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsFocused
import androidx.compose.ui.test.assertTextContains
import androidx.compose.ui.test.click
import androidx.compose.ui.test.doubleClick
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.longClick
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performImeAction
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performScrollToNode
import androidx.compose.ui.test.performTextInput
import androidx.compose.ui.test.performTouchInput
import androidx.datastore.preferences.core.PreferenceDataStoreFactory
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import com.example.scanbite.data.preferences.AllergenStore
import com.example.scanbite.ui.theme.ScanBiteTheme
import java.io.File
import java.util.concurrent.atomic.AtomicBoolean
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.runBlocking
import org.junit.After
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class ScanHomeInteractionsTest {
    @get:Rule val compose = createComposeRule()
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private val file = File(InstrumentationRegistry.getInstrumentation().targetContext.cacheDir,
        "home-ui-${System.nanoTime()}.preferences_pb")
    private val store = AllergenStore(PreferenceDataStoreFactory.create(scope = scope) { file })
    private val imeVisible = AtomicBoolean(false)

    @After fun cleanUp() { scope.cancel(); file.delete() }

    private fun showHome() {
        compose.setContent {
            val bottom = WindowInsets.ime.getBottom(LocalDensity.current)
            SideEffect { imeVisible.set(bottom > 0) }
            ScanBiteTheme { ScanHome(store, onScan = {}, modifier = Modifier.fillMaxSize()) }
        }
    }

    private fun openEditor() {
        compose.onNodeWithTag("allergen-cheese").performTouchInput {
            doubleClick(position = androidx.compose.ui.geometry.Offset(width - 3f, height / 2f))
        }
        compose.onNodeWithTag("allergen-input").assertIsFocused()
    }

    @Test fun singleTapDoesNotEdit_doubleTapFocusesAndShowsIme_addCancelDeleteRenumbers() {
        showHome()
        compose.onNodeWithTag("allergen-cheese").performTouchInput { click() }
        compose.onNodeWithTag("allergen-input").assertDoesNotExist()
        assertTrue(!imeVisible.get())
        openEditor()
        compose.waitUntil(5_000) { imeVisible.get() }
        for (name in listOf("Арахис", "Молоко", "Соя")) {
            compose.onNodeWithTag("allergen-input").performTextInput(name)
            compose.onNodeWithTag("allergen-input").performImeAction()
            compose.waitUntil(5_000) {
                compose.onNodeWithTag("allergen-input").fetchSemanticsNode()
                    .config[androidx.compose.ui.semantics.SemanticsProperties.EditableText].text.isEmpty()
            }
        }
        compose.onNodeWithText("Готово").performClick()
        compose.onNodeWithTag("allergen-list").performScrollToNode(hasText("1. Арахис"))
        compose.onNodeWithText("1. Арахис").performTouchInput { longClick() }
        compose.onNodeWithTag("delete-tomato").assertIsDisplayed()
        compose.onNodeWithText("Арахис", useUnmergedTree = true).assertIsDisplayed()
        compose.onNodeWithText("Отмена").performClick()
        compose.onNodeWithText("1. Арахис").assertIsDisplayed()
        compose.onNodeWithText("1. Арахис").performTouchInput { longClick() }
        compose.onNodeWithText("Удалить").performClick()
        compose.waitUntil(5_000) {
            compose.onAllNodes(hasText("1. Молоко")).fetchSemanticsNodes().isNotEmpty()
        }
        compose.onNodeWithText("1. Арахис").assertDoesNotExist()
        compose.onNodeWithText("1. Молоко").assertIsDisplayed()
        compose.onNodeWithTag("allergen-list").performScrollToNode(hasText("2. Соя"))
        compose.onNodeWithText("2. Соя").assertIsDisplayed()
    }

    @Test fun longListScrolls_bothHandTransitionsMoveOrbitAndPreserveDraftAndList() {
        runBlocking { for (i in 1..25) store.add("Аллерген %02d".format(i)) }
        showHome()
        compose.waitUntil(5_000) {
            compose.onAllNodes(hasText("1. Аллерген 01")).fetchSemanticsNodes().isNotEmpty()
        }
        compose.onNodeWithTag("allergen-list").performScrollToNode(hasText("25. Аллерген 25"))
        compose.onNodeWithText("25. Аллерген 25").assertIsDisplayed()
        openEditor()
        compose.onNodeWithTag("allergen-input").performTextInput("Новый аллерген")
        // Close only the keyboard; the editor and draft stay in composition.
        androidx.test.espresso.Espresso.closeSoftKeyboard()
        compose.waitUntil(5_000) { !imeVisible.get() }
        compose.onNodeWithTag("hand-toggle").performScrollTo()
        compose.mainClock.autoAdvance = false
        val right = compose.onNodeWithTag("scan-orbit").fetchSemanticsNode().positionInRoot.x
        compose.onNodeWithTag("hand-toggle").performClick()
        compose.mainClock.advanceTimeBy(250)
        val middle = compose.onNodeWithTag("scan-orbit").fetchSemanticsNode().positionInRoot.x
        compose.mainClock.advanceTimeBy(400)
        val left = compose.onNodeWithTag("scan-orbit").fetchSemanticsNode().positionInRoot.x
        assertTrue("Orbit moves continuously left", left < middle && middle < right)
        compose.onNodeWithContentDescription("Включить режим правой руки").assertIsDisplayed()
        compose.onNodeWithTag("hand-toggle").performClick()
        compose.mainClock.advanceTimeBy(650)
        val returned = compose.onNodeWithTag("scan-orbit").fetchSemanticsNode().positionInRoot.x
        assertTrue(kotlin.math.abs(returned - right) < 1f)
        compose.mainClock.autoAdvance = true
        compose.onNodeWithTag("allergen-input").performScrollTo().assertTextContains("Новый аллерген")
        compose.onNodeWithText("Готово").performClick()
        compose.onNodeWithTag("allergen-list").performScrollToNode(hasText("25. Аллерген 25"))
        compose.onNodeWithText("25. Аллерген 25").assertIsDisplayed()
    }
}
