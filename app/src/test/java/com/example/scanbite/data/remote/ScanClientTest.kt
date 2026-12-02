package com.example.scanbite.data.remote

import java.io.IOException
import kotlinx.coroutines.runBlocking
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.MultipartBody
import okhttp3.OkHttpClient
import okhttp3.Protocol
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.Response
import okhttp3.ResponseBody.Companion.toResponseBody
import okio.Buffer
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertSame
import org.junit.Assert.assertTrue
import org.junit.Test

class ScanClientTest {
    private val labelBytes = byteArrayOf(0x00, 0x01, 0xff.toByte())
    private val barcodeBytes = byteArrayOf(0x00, 0x02, 0xee.toByte())
    private val label = ScanPhoto("label.png", labelBytes.toRequestBody("image/png".toMediaType()))
    private val barcodePhoto = ScanPhoto("barcode.jpg", barcodeBytes.toRequestBody("image/jpeg".toMediaType()))

    @Test
    fun sendsOnePhotoAndEmptyAllergensWithoutBarcode() = runBlocking {
        val client = mockClient(200, unreadableJson) { request ->
            assertEquals("POST", request.method)
            assertEquals("/api/v1/scan", request.url.encodedPath)
            val parts = multipartParts(request)
            assertEquals(setOf("photo", "allergens"), parts.keys)
            assertPhoto(parts.getValue("photo"), "photo", "label.png", "image/png", labelBytes)
            assertText(parts.getValue("allergens"), "[]")
        }

        val result = client.scan(label, emptyList()) as ScanResult.UnreadablePhoto
        assertEquals(CatalogStatus.NOT_CHECKED, result.response.catalogStatus)
        assertEquals("Сфотографируйте этикетку ещё раз", result.response.message)
        assertEquals(ScanAction.RETAKE_INGREDIENTS_PHOTO, result.response.nextAction)
        assertNull(result.response.composition)
    }

    @Test
    fun sendsTwoPhotosWithBarcodeAndCyrillicAllergens() = runBlocking {
        val client = mockClient(200, successJson) { request ->
            val parts = multipartParts(request)
            assertEquals(setOf("photo", "barcode_photo", "barcode", "allergens"), parts.keys)
            assertPhoto(parts.getValue("barcode_photo"), "barcode_photo", "barcode.jpg", "image/jpeg", barcodeBytes)
            assertText(parts.getValue("barcode"), "0123456789012")
            assertText(parts.getValue("allergens"), """["арахис","молоко"]""")
        }

        val result = client.scan(label, listOf("арахис", "молоко"), barcodePhoto, "0123456789012")
        assertTrue(result is ScanResult.Success)
    }

    @Test
    fun sendsBarcodePhotoEvenWhenBarcodeWasNotRead() = runBlocking {
        val client = mockClient(200, unreadableJson) { request ->
            assertEquals(setOf("photo", "barcode_photo", "allergens"), multipartParts(request).keys)
        }

        assertTrue(client.scan(label, emptyList(), barcodePhoto) is ScanResult.UnreadablePhoto)
    }

    @Test
    fun sendsBarcodeWithoutSeparateBarcodePhoto() = runBlocking {
        val client = mockClient(200, successJson) { request ->
            val parts = multipartParts(request)
            assertEquals(setOf("photo", "barcode", "allergens"), parts.keys)
            assertText(parts.getValue("barcode"), "0123456789012")
        }

        assertTrue(client.scan(label, emptyList(), barcode = "0123456789012") is ScanResult.Success)
    }

    @Test
    fun preservesFieldsForResultScreen() = runBlocking {
        val result = mockClient(200, successJson).scan(label, listOf("арахис")) as ScanResult.Success
        val response = result.response
        val product = requireNotNull(response.product)
        val composition = requireNotNull(response.composition)
        assertEquals(CatalogStatus.FOUND, response.catalogStatus)
        assertEquals("0123456789012", product.barcode)
        assertEquals("https://images.example.test/oats.jpg", product.imageUrl)
        assertEquals(CompositionSource.CATALOG_TEXT, composition.source)
        assertEquals("Состав: смесь (овёс), Е-999.", composition.text)
        assertEquals("овёс", composition.ingredients.single().children.single().name)
        assertEquals(
            AllergenWarning(AllergenWarningKind.MAY_CONTAIN, "арахис", "Следы арахиса", "Возможны следы арахиса"),
            response.allergenWarnings.single(),
        )
        assertEquals(
            ScanAdditive(AdditiveStatus.UNKNOWN_CODE, "E999", null, null, "Е-999",
                description = "Нет расшифровки в справочнике"),
            response.additives.first(),
        )
        val legacyKnown = response.additives.last()
        assertEquals("куркумин", legacyKnown.name)
        assertEquals("краситель", legacyKnown.function)
        assertNull(legacyKnown.nameRu)
        assertEquals("", legacyKnown.description)
        assertNull(legacyKnown.source)
        assertTrue(response.beneficialComponents.isEmpty())
        assertTrue(response.pointsOfAttention.isEmpty())
        assertTrue(response.vitaminsAndMinerals.isEmpty())
        val profile = requireNotNull(response.ingredientProfiles.first().profile)
        assertEquals(234L, profile.fdcId)
        assertEquals(UsdaDataset.FOUNDATION_FOODS, profile.dataset)
        assertEquals("2026-10 v2", profile.datasetVersion)
        assertEquals(NutrientBasis.PER_100G_INGREDIENT, profile.basis)
        assertEquals(IngredientNutrient("Магний", 138.5, "мг"), profile.nutrients.single())
        assertEquals(IngredientProfile("смесь", null), response.ingredientProfiles.last())
        assertNull(response.summary)
    }

    @Test
    fun decodesEnrichedResultBlocksAndAllAdditiveKinds() = runBlocking {
        val version = "0000000000000000000000000000000000000001"
        val usda = UsdaReference("usda", UsdaDataset.FOUNDATION_FOODS, "fixture-foundation-01", 910001, "fixture:USDA")
        val curcumin = CatalogReference("open_food_facts", "en:e100", version, "fixture:Open Food Facts")
        val curcuminDescription = "«куркумин» — пищевая добавка. Назначение по справочнику: краситель."
        val stabiliserDescription = "«тестовый стабилизатор» — пищевая добавка."
        val usdaJson = """{"kind":"usda","dataset":"foundation_foods","dataset_version":"fixture-foundation-01",
            "fdc_id":910001,"origin":"fixture:USDA"}"""
        val curcuminJson = """{"kind":"open_food_facts","entry_id":"en:e100","version":"$version",
            "origin":"fixture:Open Food Facts"}"""
        val payload = """
            {
              "status":"ok","catalog_status":"not_checked","product":null,
              "composition":{"source":"uploaded_photo_ocr","text":"Состав: овёс, куркумин.","ingredients":[
                {"name":"овёс","children":[]},{"name":"куркумин","children":[]}
              ]},
              "allergen_warnings":[],"ingredient_profiles":[],
              "additives":[
                {"status":"known","code":"E100","name":"Curcumin","name_ru":"куркумин","function":"краситель",
                 "description":"$curcuminDescription","evidence":"куркумин (E100)","source":$curcuminJson},
                {"status":"known","code":null,"name":"тестовый стабилизатор","name_ru":null,"function":null,
                 "description":"$stabiliserDescription","evidence":"тестовый стабилизатор",
                 "source":{"kind":"open_food_facts","entry_id":"en:fixture-stabiliser","version":"$version",
                           "origin":"fixture:Open Food Facts"}},
                {"status":"unknown_code","code":"E9999","name":null,"name_ru":null,"function":null,
                 "description":"Нет расшифровки в справочнике","evidence":"Е-9999","source":null}
              ],
              "beneficial_components":[{"name":"клетчатка","ingredient":"овёс","amount":9.5,"unit":"G",
                "basis":"per_100g_ingredient","basis_label":"на 100 г ингредиента","source":$usdaJson}],
              "points_of_attention":[{"name":"Контрольный пункт","explanation":"Подтверждено тестовым источником.",
                "source":$curcuminJson}],
              "vitamins_and_minerals":[{"name":"магний","ingredient":"овёс","amount":145,"unit":"MG",
                "basis":"per_100g_ingredient","basis_label":"на 100 г ингредиента","source":$usdaJson}],
              "summary":{"source":"template","text":"В овсе есть клетчатка и магний."},
              "message":null,"next_action":null
            }
        """.trimIndent()

        val response = (mockClient(200, payload).scan(label, emptyList()) as ScanResult.Success).response
        val fibre = NutrientFact("клетчатка", "овёс", 9.5, "G", NutrientBasis.PER_100G_INGREDIENT,
            "на 100 г ингредиента", usda)
        assertEquals(listOf(fibre), response.beneficialComponents)
        assertEquals(listOf(fibre.copy(name = "магний", amount = 145.0, unit = "MG")), response.vitaminsAndMinerals)
        assertEquals(listOf(AttentionPoint("Контрольный пункт", "Подтверждено тестовым источником.", curcumin)),
            response.pointsOfAttention)
        assertEquals(listOf(
            ScanAdditive(AdditiveStatus.KNOWN, "E100", "Curcumin", "краситель", "куркумин (E100)",
                "куркумин", curcuminDescription, curcumin),
            ScanAdditive(AdditiveStatus.KNOWN, null, "тестовый стабилизатор", null, "тестовый стабилизатор",
                null, stabiliserDescription, curcumin.copy(entryId = "en:fixture-stabiliser")),
            ScanAdditive(AdditiveStatus.UNKNOWN_CODE, "E9999", null, null, "Е-9999",
                description = "Нет расшифровки в справочнике"),
        ), response.additives)
    }

    @Test
    fun decodesExplicitlyEmptyResultBlocks() = runBlocking {
        val payload = """
            {
              "status":"ok","catalog_status":"not_checked","product":null,
              "composition":{"source":"uploaded_photo_ocr","text":"Состав: яблоко, вода.","ingredients":[]},
              "allergen_warnings":[],"additives":[],"ingredient_profiles":[],
              "beneficial_components":[],"points_of_attention":[],"vitamins_and_minerals":[],
              "summary":{"source":"template","text":"Подтверждённых характеристик для пояснения недостаточно."},
              "message":null,"next_action":null
            }
        """.trimIndent()

        val response = (mockClient(200, payload).scan(label, emptyList()) as ScanResult.Success).response
        assertTrue(response.beneficialComponents.isEmpty())
        assertTrue(response.pointsOfAttention.isEmpty())
        assertTrue(response.vitaminsAndMinerals.isEmpty())
        assertEquals(SummarySource.TEMPLATE, response.summary?.source)
    }

    @Test
    fun readsSummaryAndCatalogMessageWithSuccessfulOcr() = runBlocking {
        val json = """
            {
              "status":"ok","catalog_status":"not_found","product":null,
              "composition":{"source":"uploaded_photo_ocr","text":"Овёс","ingredients":[]},
              "allergen_warnings":[],"additives":[],"ingredient_profiles":[],
              "summary":{"source":"template","text":"В составе указан овёс."},
              "message":"Товар пока не найден в каталоге","next_action":null
            }
        """.trimIndent()
        val result = mockClient(200, json).scan(label, emptyList()) as ScanResult.Success

        assertEquals(ScanSummary(SummarySource.TEMPLATE, "В составе указан овёс."), result.response.summary)
        assertEquals(CatalogStatus.NOT_FOUND, result.response.catalogStatus)
        assertEquals("Товар пока не найден в каталоге", result.response.message)
        assertNull(result.response.nextAction)
    }

    @Test
    fun returnsStructuredErrorsWithHttpCodeAndRetryability() = runBlocking {
        val invalid = """{"status":"invalid_request","error":{"code":"invalid_photo","message":"Неверное фото","retryable":false}}"""
        val unavailable = """{"status":"technical_error","error":{"code":"ocr_unavailable","message":"OCR недоступен","retryable":true}}"""
        val internal = """{"status":"technical_error","error":{"code":"internal_error","message":"Сбой","retryable":false}}"""
        val cases = listOf(
            Triple(400, invalid, ScanErrorResponse(ScanErrorStatus.INVALID_REQUEST, ScanError("invalid_photo", "Неверное фото", false))),
            Triple(415, invalid, ScanErrorResponse(ScanErrorStatus.INVALID_REQUEST, ScanError("invalid_photo", "Неверное фото", false))),
            Triple(422, invalid, ScanErrorResponse(ScanErrorStatus.INVALID_REQUEST, ScanError("invalid_photo", "Неверное фото", false))),
            Triple(503, unavailable, ScanErrorResponse(ScanErrorStatus.TECHNICAL_ERROR, ScanError("ocr_unavailable", "OCR недоступен", true))),
            Triple(500, internal, ScanErrorResponse(ScanErrorStatus.TECHNICAL_ERROR, ScanError("internal_error", "Сбой", false))),
        )

        for ((httpCode, json, expected) in cases) {
            assertEquals(ScanResult.ApiError(httpCode, expected), mockClient(httpCode, json).scan(label, emptyList()))
        }
    }

    @Test
    fun handlesResponsesOutsideContract() = runBlocking {
        for ((code, payload) in listOf(200 to """{"status":"ok"}""", 204 to "", 502 to "<html>Bad Gateway</html>")) {
            assertEquals(ScanResult.UnexpectedResponse(code), mockClient(code, payload).scan(label, emptyList()))
        }
    }

    @Test
    fun returnsNetworkErrorWhenConnectionFails() = runBlocking {
        val failure = IOException("connection lost")
        val http = OkHttpClient.Builder().addInterceptor { throw failure }.build()
        val result = ScanClient.create("http://example.test", http).scan(label, emptyList())

        assertSame(failure, (result as ScanResult.NetworkError).cause)
    }

    private fun mockClient(code: Int, json: String, inspect: (Request) -> Unit = {}): ScanClient {
        val http = OkHttpClient.Builder().addInterceptor { chain ->
            inspect(chain.request())
            Response.Builder()
                .request(chain.request())
                .protocol(Protocol.HTTP_1_1)
                .code(code)
                .message("Test response")
                .body(json.toResponseBody("application/json".toMediaType()))
                .build()
        }.build()
        return ScanClient.create("http://example.test", http)
    }

    private fun multipartParts(request: Request): Map<String, MultipartBody.Part> {
        val body = request.body as MultipartBody
        val wire = Buffer()
        body.writeTo(wire)
        assertEquals("multipart/form-data", body.contentType().toString().substringBefore(';'))
        assertTrue(wire.readUtf8().startsWith("--${body.boundary}\r\n"))
        val parts = body.parts.associateBy { part ->
            requireNotNull(part.headers?.get("Content-Disposition")).substringAfter("name=\"").substringBefore('"')
        }
        assertEquals(body.parts.size, parts.size)
        return parts
    }

    private fun assertPhoto(part: MultipartBody.Part, field: String, name: String, type: String, bytes: ByteArray) {
        assertEquals("form-data; name=\"$field\"; filename=\"$name\"", part.headers?.get("Content-Disposition"))
        assertEquals(type, part.body.contentType().toString())
        val buffer = Buffer()
        part.body.writeTo(buffer)
        assertArrayEquals(bytes, buffer.readByteArray())
    }

    private fun assertText(part: MultipartBody.Part, value: String) {
        assertEquals("text/plain; charset=utf-8", part.body.contentType().toString())
        val buffer = Buffer()
        part.body.writeTo(buffer)
        assertEquals(value, buffer.readUtf8())
    }

    private val unreadableJson = """
        {
          "status":"unreadable_photo","catalog_status":"not_checked","product":null,
          "composition":null,"allergen_warnings":[],"additives":[],"ingredient_profiles":[],
          "summary":null,"message":"Сфотографируйте этикетку ещё раз",
          "next_action":"retake_ingredients_photo"
        }
    """.trimIndent()

    private val successJson = """
        {
          "status":"ok","catalog_status":"found",
          "product":{"barcode":"0123456789012","name":"Овсяная смесь","image_url":"https://images.example.test/oats.jpg"},
          "composition":{
            "source":"catalog_text","text":"Состав: смесь (овёс), Е-999.",
            "ingredients":[{"name":"смесь","children":[{"name":"овёс","children":[]}]}]
          },
          "allergen_warnings":[
            {"kind":"may_contain","allergen":"арахис","evidence":"Следы арахиса","message":"Возможны следы арахиса"}
          ],
          "additives":[
            {"status":"unknown_code","code":"E999","name":null,"function":null,"evidence":"Е-999"},
            {"status":"known","code":"E100","name":"куркумин","function":"краситель","evidence":"Е100"}
          ],
          "ingredient_profiles":[
            {"ingredient":"овёс","profile":{
              "fdc_id":234,"dataset":"foundation_foods","dataset_version":"2026-10 v2","basis":"per_100g_ingredient",
              "nutrients":[{"name":"Магний","amount":138.5,"unit":"мг"}]
            }},
            {"ingredient":"смесь","profile":null}
          ],
          "summary":null,"message":null,"next_action":null
        }
    """.trimIndent()
}
