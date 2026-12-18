package com.example.linktolinux

import org.json.JSONObject

/**
 * Link Display settings sent by the desktop status reply.
 *
 * The phone uses the same profile, frame rate and bitrate for its own encoder
 * so both directions of a Link Display session follow one choice.
 */
internal data class PhoneDisplayConfig(
    val mode: String = "extend",
    val profile: String = "Balanced",
    val width: Int = 1280,
    val height: Int = 720,
    val fps: Int = 30,
    val bitrateMbps: Int = 4,
    val codec: String = "h264",
    val audio: Boolean = true,
    val touch: Boolean = true,
    val hardware: Boolean = true,
    val scale: Double = 1.0,
    val orientation: String = "landscape",
) {
    val targetLongEdge: Int
        get() = maxOf(width, height).coerceIn(480, 1600)
}

internal object UsbLinkStore {
    /** Desktop USB tether address advertised for display streams, or empty. */
    @Volatile
    var host: String = ""

    fun update(value: String) {
        host = value.trim()
    }
}

internal object DisplayConfigStore {
    @Volatile
    var current: PhoneDisplayConfig = PhoneDisplayConfig()

    fun update(json: JSONObject) {
        val profile = json.optString("profile", current.profile)
        current = PhoneDisplayConfig(
            mode = json.optString("mode", current.mode),
            profile = profile.ifBlank { current.profile },
            width = json.optInt("width", current.width).coerceIn(480, 2560),
            height = json.optInt("height", current.height).coerceIn(360, 1600),
            fps = json.optInt("fps", current.fps).coerceIn(15, 60),
            bitrateMbps = json.optInt("bitrate_mbps", current.bitrateMbps).coerceIn(1, 25),
            codec = json.optString("codec", current.codec).ifBlank { "h264" },
            audio = json.optBoolean("audio", current.audio),
            touch = json.optBoolean("touch", current.touch),
            hardware = json.optBoolean("hardware", current.hardware),
            scale = json.optDouble("scale", current.scale * 100.0) / 100.0,
            orientation = json.optString("orientation", current.orientation).ifBlank { "landscape" },
        )
    }

    fun resetForTests() {
        current = PhoneDisplayConfig()
        UsbLinkStore.host = ""
    }
}
