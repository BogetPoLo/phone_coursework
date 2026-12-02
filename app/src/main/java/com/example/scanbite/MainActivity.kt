package com.example.scanbite

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.viewModels
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.TextButton
import androidx.compose.ui.graphics.Color
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.runtime.SideEffect
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.material3.MaterialTheme
import androidx.core.view.WindowCompat
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.example.scanbite.data.preferences.AllergenStore
import com.example.scanbite.ui.allergens.AllergenScreen
import com.example.scanbite.ui.scan.ScanScreen
import com.example.scanbite.ui.scan.ScanViewModel
import com.example.scanbite.ui.theme.ScanBiteTheme

class MainActivity : ComponentActivity() {
    private val allergens by lazy { AllergenStore(applicationContext) }
    private val scanViewModel by viewModels<ScanViewModel> { ScanViewModel.factory(applicationContext, allergens) }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        setContent {
            ScanBiteTheme {
                var tab by rememberSaveable { mutableStateOf(0) }
                BackHandler(enabled = tab == 1) { tab = 0 }
                val systemDark = isSystemInDarkTheme()
                SideEffect {
                    WindowCompat.getInsetsController(window, window.decorView).apply {
                        isAppearanceLightStatusBars = tab != 0 && !systemDark
                        isAppearanceLightNavigationBars = tab != 0 && !systemDark
                    }
                }
                Scaffold(modifier = Modifier.fillMaxSize(), containerColor = if (tab == 0) Color(0xFF131313) else MaterialTheme.colorScheme.background) { innerPadding ->
                    if (tab == 0) {
                        ScanScreen(scanViewModel, allergens, onAllergens = { tab = 1 },
                            modifier = Modifier.fillMaxSize().padding(innerPadding))
                    } else {
                        Column(Modifier.padding(innerPadding)) {
                            TextButton(onClick = { tab = 0 }) { Text("Назад к сканированию") }
                            AllergenScreen(allergens, Modifier.fillMaxSize().padding(16.dp))
                        }
                    }
                }
            }
        }
    }
}
