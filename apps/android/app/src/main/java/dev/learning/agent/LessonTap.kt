package dev.learning.agent

import java.util.UUID
import org.json.JSONArray
import org.json.JSONObject

// Recorder writes a 44-byte WAV header and mono, 16-bit PCM at 16 kHz.
internal fun recordedOffsetMs(wavBytes: Long): Long = (wavBytes - 44L).coerceAtLeast(0L) / 32L

/** Persist the page visible at the tap, never the page visible at upload time. */
internal data class LessonTap(
    val id: String,
    val recording: String,
    val offsetMs: Long,
    val asset: String,
    val revision: String,
    val page: Int,
) {
    init {
        require(page in 1..6000 && offsetMs in 0..86400000L)
        require(listOf(id, recording, asset, revision).all { UUID.fromString(it).toString() == it })
    }

    fun json(): JSONObject = JSONObject()
        .put("mark_id", id).put("recording_id", recording).put("offset_ms", offsetMs)
        .put("material_id", asset).put("file_revision", revision).put("page", page)

    companion object {
        fun at(recording: String, ms: Long, asset: String, page: Int) =
            LessonTap(UUID.randomUUID().toString(), recording, ms, asset, asset, page)

        fun from(row: JSONObject) = LessonTap(
            row.getString("mark_id"), row.getString("recording_id"), row.getLong("offset_ms"),
            row.getString("material_id"), row.getString("file_revision"), row.getInt("page"),
        )
    }
}

internal fun List<LessonTap>.addTap(recording: String, tap: LessonTap): List<LessonTap> {
    require(tap.recording == recording)
    val existing = firstOrNull { it.id == tap.id }
    if (existing != null) {
        require(existing == tap)
        return this
    }
    require(size < 64)
    return this + tap
}

internal fun List<LessonTap>.payload() = JSONArray().also { array -> forEach { array.put(it.json()) } }
