package com.example.scanbite.data.preferences

import android.content.Context
import androidx.datastore.core.DataStore
import androidx.datastore.preferences.core.Preferences
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.stringSetPreferencesKey
import androidx.datastore.preferences.preferencesDataStore
import kotlinx.coroutines.flow.map

private val Context.allergenDataStore by preferencesDataStore(name = "allergens")

class AllergenStore internal constructor(private val dataStore: DataStore<Preferences>) {
    constructor(context: Context) : this(context.applicationContext.allergenDataStore)

    val allergens = dataStore.data.map { preferences ->
        preferences[allergenKey].orEmpty().sortedWith(String.CASE_INSENSITIVE_ORDER)
    }

    suspend fun add(name: String) {
        val value = name.trim()
        if (value.isEmpty()) return
        dataStore.edit { preferences ->
            val current = preferences[allergenKey].orEmpty()
            if (current.none { it.equals(value, ignoreCase = true) }) {
                preferences[allergenKey] = current + value
            }
        }
    }

    suspend fun remove(name: String) {
        val value = name.trim()
        dataStore.edit { preferences ->
            val current = preferences[allergenKey].orEmpty()
            preferences[allergenKey] = current.filterNot { it.equals(value, ignoreCase = true) }.toSet()
        }
    }

    private companion object {
        val allergenKey = stringSetPreferencesKey("personal_allergens")
    }
}
