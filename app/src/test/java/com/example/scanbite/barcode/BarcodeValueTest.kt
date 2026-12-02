package com.example.scanbite.barcode

import com.google.mlkit.vision.barcode.common.Barcode
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class BarcodeValueTest {
    @Test fun preservesEanLeadingZerosAndNormalizesUpcRepresentation() {
        assertEquals("0123456789012", retailBarcodeValue("0123456789012", Barcode.FORMAT_EAN_13))
        assertEquals("0123456789012", retailBarcodeValue("123456789012", Barcode.FORMAT_UPC_A))
        assertEquals("00123456", retailBarcodeValue("00123456", Barcode.FORMAT_EAN_8))
    }

    @Test fun rejectsNonDigitsAndShortItf() {
        assertNull(retailBarcodeValue("01234567890I2", Barcode.FORMAT_EAN_13))
        assertNull(retailBarcodeValue("123456", Barcode.FORMAT_ITF))
        assertNull(retailBarcodeValue(null, Barcode.FORMAT_EAN_13))
    }
}
