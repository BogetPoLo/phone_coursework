package com.example.scanbite.data.preferences

import androidx.datastore.preferences.core.PreferenceDataStoreFactory
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import java.io.File
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancelAndJoin
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class AllergenStoreTest {
    @Test
    fun persistsAddAndRemoveAcrossStoreRecreation() = runBlocking {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val directory = File(context.cacheDir, "allergen-store-" + System.nanoTime())
        val data = File(directory, "test.preferences_pb")
        try {
            withStore(data) { store ->
                assertEquals(emptyList<String>(), store.allergens.first())
                store.add(" арахис ")
                store.add("АРАХИС")
                store.add("молоко")
                store.add(" ")
            }
            withStore(data) { store ->
                assertEquals(listOf("арахис", "молоко"), store.allergens.first())
                store.remove("Молоко")
            }
            withStore(data) { store ->
                assertEquals(listOf("арахис"), store.allergens.first())
            }
        } finally {
            directory.deleteRecursively()
        }
    }

    private suspend fun withStore(file: File, block: suspend (AllergenStore) -> Unit) {
        val job = SupervisorJob()
        val dataStore = PreferenceDataStoreFactory.create(scope = CoroutineScope(Dispatchers.IO + job)) { file }
        try {
            block(AllergenStore(dataStore))
        } finally {
            job.cancelAndJoin()
        }
    }
}
