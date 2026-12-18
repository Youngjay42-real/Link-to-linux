package com.example.linktolinux

import org.json.JSONObject
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Test

class DisplayConfigTest {
    @After
    fun tearDown() {
        DisplayConfigStore.resetForTests()
    }

    @Test
    fun parsesDesktopProfileAndClampsValues() {
        DisplayConfigStore.update(
            JSONObject()
                .put("mode", "mirror_android")
                .put("profile", "High Quality")
                .put("width", 99999)
                .put("height", 1080)
                .put("fps", 120)
                .put("bitrate_mbps", 0)
                .put("codec", "h264")
                .put("audio", false)
                .put("touch", true)
                .put("hardware", true)
                .put("scale", 150)
                .put("orientation", "portrait"),
        )
        val config = DisplayConfigStore.current
        assertEquals("mirror_android", config.mode)
        assertEquals("High Quality", config.profile)
        assertEquals(2560, config.width)
        assertEquals(1080, config.height)
        assertEquals(60, config.fps)
        assertEquals(1, config.bitrateMbps)
        assertFalse(config.audio)
        assertEquals(1.5, config.scale, 0.001)
        assertEquals(1600, config.targetLongEdge)
    }

    @Test
    fun storesAndClearsUsbLinkAddress() {
        UsbLinkStore.update("192.168.42.2")
        assertEquals("192.168.42.2", UsbLinkStore.host)
        UsbLinkStore.update("  ")
        assertEquals("", UsbLinkStore.host)
    }

    @Test
    fun keepsPreviousValuesWhenFieldsAreMissing() {
        DisplayConfigStore.current = PhoneDisplayConfig(profile = "Balanced", width = 1280, height = 720, fps = 30, bitrateMbps = 4)
        DisplayConfigStore.update(JSONObject().put("mode", "extend"))
        val config = DisplayConfigStore.current
        assertEquals("extend", config.mode)
        assertEquals("Balanced", config.profile)
        assertEquals(1280, config.width)
        assertEquals(30, config.fps)
    }
}
