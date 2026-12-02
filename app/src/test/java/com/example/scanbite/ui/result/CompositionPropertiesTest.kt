package com.example.scanbite.ui.result

import com.example.scanbite.data.remote.*
import com.example.scanbite.ui.scan.ScanStage
import kotlinx.coroutines.runBlocking
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.MultipartBody
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.ResponseBody
import okhttp3.ResponseBody.Companion.toResponseBody
import org.junit.Assert.*
import org.junit.Test
import retrofit2.Response

class CompositionPropertiesTest {
    private fun response(name: String) = runBlocking {
        val payload = requireNotNull(javaClass.getResource("/scan-result/$name.json")).readText()
        val client = ScanClient(object : ScanApi {
            override suspend fun scan(body: MultipartBody): Response<ResponseBody> =
                Response.success(payload.toResponseBody("application/json".toMediaType()))
        })
        val photo = ScanPhoto("photo.png", byteArrayOf(1).toRequestBody("image/png".toMediaType()))
        ScanStage.Result((client.scan(photo, emptyList()) as ScanResult.Success).response)
    }

    @Test fun realKimchiResponsePreservesSummaryAndFiveKnownCards() {
        val result = response("kimchi")
        assertEquals("Подтверждённых данных для сводки состава нет.", result.properties.text)
        assertEquals(SummarySource.TEMPLATE, result.response.properties?.source)
        assertEquals(listOf("E536", "E501(i)", "E412", "E452(i)", "E621"), result.response.additives.map { it.code })
        val cards = result.response.additives.map { it.cardContent() }
        assertEquals(listOf("E536 · ферроцианид калия", "E501(i) · Карбонат калия", "E412 · Гуаровая камедь",
            "E452(i) · Sodium polyphosphate", "E621 · Глутамат натрия"), cards.map { it.title })
        assertTrue(cards.none { it.unknownCode })
        assertNull(cards.first().function)
        result.response.additives.zip(cards).forEach { (dto, card) ->
            assertEquals(dto.description, card.description)
            assertEquals(dto.function, card.function)
        }
    }

    @Test fun populatedSummaryIsPassedVerbatimAndSurvivesAllergenWarning() {
        val result = response("filled")
        assertEquals(result.response.properties?.text, result.properties.text)
        assertTrue(result.properties.text.contains("на 100 г ингредиента"))
        assertTrue(result.properties.text.contains("яйца"))
        val warning = AllergenWarning(AllergenWarningKind.CONTAINS, "молоко", "молоко", "Содержит молоко")
        val warned = ScanStage.Result(result.response.copy(allergenWarnings = listOf(warning), summary = null))
        assertEquals(result.properties.text, warned.properties.text)
        assertEquals(warning, warned.response.allergenWarnings.single())
    }

    @Test fun absentOrBlankPropertiesUseFallbackWithoutSubstitutingOldSummary() {
        val response = response("filled").response
        for (properties in listOf(null, ScanSummary(SummarySource.TEMPLATE, " "))) {
            assertEquals("Подтверждённых данных для сводки состава нет.",
                ScanStage.Result(response.copy(properties = properties)).properties.text)
        }
    }

    @Test fun translationWinsAndOnlyExplicitUnknownStatusGetsUnknownLabel() {
        val additive = response("kimchi").response.additives[3]
        assertEquals("E452(i) · Русское имя", additive.copy(nameRu = "Русское имя").cardContent().title)
        assertEquals("E452(i) · Sodium polyphosphate", additive.copy(nameRu = " ").cardContent().title)
        assertFalse(additive.copy(nameRu = null, name = null, function = null, description = "").cardContent().unknownCode)
        val unknown = additive.copy(status = AdditiveStatus.UNKNOWN_CODE, code = "E9999", evidence = "Е-9999")
        assertTrue(unknown.cardContent().unknownCode)
        assertEquals("Е-9999", unknown.cardContent().title)
    }
}
