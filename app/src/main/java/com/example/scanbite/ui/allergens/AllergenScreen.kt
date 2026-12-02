package com.example.scanbite.ui.allergens

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.Button
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.example.scanbite.data.preferences.AllergenStore
import java.io.IOException
import kotlinx.coroutines.flow.catch
import kotlinx.coroutines.launch

@Composable
fun AllergenScreen(store: AllergenStore, modifier: Modifier = Modifier) {
    var name by rememberSaveable { mutableStateOf("") }
    var error by remember { mutableStateOf<String?>(null) }
    val scope = rememberCoroutineScope()
    val allergensFlow = remember(store) {
        store.allergens.catch { cause ->
            if (cause !is IOException) throw cause
            error = "Не удалось прочитать список аллергенов"
        }
    }
    val allergens by allergensFlow.collectAsStateWithLifecycle(initialValue = null)

    fun edit(operation: suspend () -> Unit) {
        scope.launch {
            try {
                operation()
                error = null
            } catch (_: IOException) {
                error = "Не удалось сохранить список аллергенов"
            }
        }
    }

    LazyColumn(modifier, verticalArrangement = Arrangement.spacedBy(8.dp)) {
        item {
            OutlinedTextField(
                value = name,
                onValueChange = { name = it },
                label = { Text("Аллерген") },
                singleLine = true,
                modifier = Modifier.fillMaxWidth(),
            )
            Button(onClick = {
                val value = name
                edit {
                    store.add(value)
                    if (name == value) name = ""
                }
            }, enabled = name.isNotBlank()) { Text("Добавить") }
            error?.let { Text(it, color = MaterialTheme.colorScheme.error) }
        }
        if (allergens?.isEmpty() == true && error == null) item { Text("Список аллергенов пуст") }
        items(allergens.orEmpty(), key = { it }) { allergen ->
            Row(Modifier.fillMaxWidth(), Arrangement.SpaceBetween, Alignment.CenterVertically) {
                Text(allergen, Modifier.weight(1f))
                TextButton(onClick = { edit { store.remove(allergen) } }) { Text("Удалить") }
            }
        }
    }
}
