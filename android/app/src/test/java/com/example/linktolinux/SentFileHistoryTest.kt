package com.example.linktolinux

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotEquals
import org.junit.Test

class SentFileHistoryTest {
    @Test
    fun sameNameAndSizeMatch() {
        assertEquals(sentFileKey("notes.txt", 12), sentFileKey("notes.txt", 12))
    }

    @Test
    fun differentSizeIsADifferentFile() {
        assertNotEquals(sentFileKey("notes.txt", 12), sentFileKey("notes.txt", 13))
    }
}
