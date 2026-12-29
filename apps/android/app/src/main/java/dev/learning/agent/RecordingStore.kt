package dev.learning.agent

import android.util.AtomicFile
import java.io.File
import java.util.UUID
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import org.json.JSONObject

internal enum class RecordingUploadState { UNASSIGNED, SAVED, UPLOADING, UPLOADED, FAILED }

internal data class LocalRecording(
    val id: String,
    val lessonId: String?,
    val course: String?,
    val state: RecordingUploadState,
    val sent: Long = 0,
    val size: Long = 0,
    val message: String? = null,
    val createdAt: Long,
    val marksMs: List<Long> = emptyList(),
    val pageMarks: List<LessonTap> = emptyList(),
    val pagesPending: Boolean = false,
    val uploadedAt: Long? = null,
    // Derived from the actual file every time, never trusted from the metadata.
    val localAudio: File? = null,
    val downloadedAt: Long? = null,
) {
    val markCount: Int get() = marksMs.size + pageMarks.size
    val offsets: List<Long> get() = (marksMs + pageMarks.map { it.offsetMs }).distinct().sorted()
}

internal class RecordingStore(private val directory: File) {
    companion object {
        private const val SUFFIX = ".recording.json"
        private val lock = Any()
        private val activeUploads = mutableSetOf<File>()
        private val changes = MutableStateFlow(0L)
        val changed = changes.asStateFlow()

        fun updated() {
            changes.update { it + 1 }
        }

        private fun validId(value: String) = runCatching {
            UUID.fromString(value).toString() == value
        }.getOrDefault(false)
    }

    private fun metadata(id: String) = AtomicFile(File(directory, id + SUFFIX))

    private fun read(id: String): LocalRecording? = runCatching {
        val json = JSONObject(String(metadata(id).readFully(), Charsets.UTF_8))
        val rawMarks = json.optJSONArray("marksMs")
        val marks = if (rawMarks == null) emptyList() else List(rawMarks.length()) { rawMarks.optLong(it) }
        LocalRecording(
            id = id,
            lessonId = json.optString("lesson").takeIf(String::isNotEmpty),
            course = json.optString("course").takeIf(String::isNotEmpty),
            state = RecordingUploadState.valueOf(json.getString("state")),
            sent = json.optLong("sent"),
            size = json.optLong("size"),
            message = json.optString("message").takeIf(String::isNotEmpty),
            createdAt = json.getLong("createdAt"),
            downloadedAt = json.optLong("downloadedAt").takeIf { it > 0 },
            uploadedAt = json.optLong("uploadedAt").takeIf { it > 0 },
            marksMs = marks,
            pagesPending = json.optBoolean("pagesPending"),
            pageMarks = json.optJSONArray("marks")?.objects().orEmpty().mapNotNull { item ->
                runCatching { LessonTap.from(item) }.getOrNull()?.takeIf { it.recording == id }
            },
        )
    }.getOrNull()

    fun save(row: LocalRecording) = synchronized(lock) {
        val meta = metadata(row.id)
        val out = meta.startWrite()
        try {
            val marksArray = org.json.JSONArray().apply { row.marksMs.forEach { put(it) } }
            val json = JSONObject()
                .put("lesson", row.lessonId)
                .put("course", row.course)
                .put("state", row.state.name)
                .put("sent", row.sent)
                .put("size", row.size)
                .put("message", row.message)
                .put("createdAt", row.createdAt)
                .put("uploadedAt", row.uploadedAt)
                .put("downloadedAt", row.downloadedAt)
                .put("marksMs", marksArray)
                .put("marks", row.pageMarks.payload())
                .put("pagesPending", row.pagesPending)
            out.write(json.toString().toByteArray(Charsets.UTF_8))
            meta.finishWrite(out)
        } catch (e: Exception) {
            meta.failWrite(out)
            throw e
        }
        updated()
    }

    fun addMark(id: String, offsetMs: Long, tap: LessonTap? = null): Int = synchronized(lock) {
        val existing = read(id) ?: return 0
        if (existing.markCount >= 64 ||
            existing.state !in setOf(RecordingUploadState.UNASSIGNED, RecordingUploadState.SAVED)) return 0
        val updated = if (tap == null) {
            existing.copy(marksMs = (existing.marksMs + offsetMs.coerceAtLeast(0L)).distinct())
        } else {
            require(tap.offsetMs == offsetMs)
            existing.copy(pageMarks = existing.pageMarks.addTap(id, tap))
        }
        save(updated)
        updated.markCount
    }

    fun audio() = directory.listFiles { file -> file.isFile && file.extension == "wav" }
        .orEmpty()
        .sortedBy(File::lastModified)

    fun uploading(file: File, action: () -> Unit) {
        synchronized(lock) { activeUploads.add(file) }
        try {
            action()
        } finally {
            synchronized(lock) { activeUploads.remove(file) }
            updated()
        }
    }

    fun row(file: File): LocalRecording? = synchronized(lock) {
        val name = file.nameWithoutExtension
        val id = name.substringAfter('_', "")
        if (!validId(id)) return null
        val length = file.length()
        val stored = read(id)
        if (stored != null) {
            // An unfinished upload becomes pending again after a process restart.
            val state = if (stored.state == RecordingUploadState.UPLOADING && file !in activeUploads) {
                RecordingUploadState.SAVED
            } else stored.state
            return stored.copy(
                state = state,
                localAudio = file.takeIf { length > 44 },
                size = if (state == RecordingUploadState.UPLOADED) stored.size else length,
            )
        }
        val lesson = name.substringBefore('_').takeIf(::validId)
        LocalRecording(
            id = id,
            lessonId = lesson,
            course = null,
            state = if (lesson == null) RecordingUploadState.UNASSIGNED else RecordingUploadState.SAVED,
            size = length,
            localAudio = file.takeIf { length > 44 },
            createdAt = file.lastModified(),
        )
    }

    fun releaseLocal(row: LocalRecording, verifiedHash: String) {
        val file = requireNotNull(row.localAudio)
        val digest = java.security.MessageDigest.getInstance("SHA-256")
        java.security.DigestInputStream(file.inputStream(), digest).use { stream ->
            val buf = ByteArray(65536)
            while (stream.read(buf) > 0) { /* hash without loading the lecture into memory */ }
        }
        check(verifiedHash == digest.digest().joinToString("") { "%02x".format(it) }) {
            "本机和云端原声不一致，已保留本机副本。"
        }
        synchronized(lock) {
            val current = read(row.id)
            check(current?.state == RecordingUploadState.UPLOADED && file == original(row.id)
                && current.size == file.length() && file !in activeUploads) { "录音状态有变化，请刷新。" }
            check(file.delete()) { "无法释放本机副本。" }
            updated()
        }
    }

    fun updateTimeMark(row: LocalRecording, offset: Long, remove: Boolean) = synchronized(lock) {
        val current = read(row.id) ?: row
        check(current.state != RecordingUploadState.UPLOADING) { "请等上传完成后再修改标记。" }
        val offsets = if (remove) current.marksMs - offset else (current.marksMs + offset).distinct()
        check(offsets.size <= 64 || current.state == RecordingUploadState.UPLOADED) { "本条录音最多 64 个标记。" }
        save(current.copy(marksMs = offsets))
    }

    fun original(id: String): File? {
        if (!validId(id)) return null
        return audio().firstOrNull { it.name.endsWith("_$id.wav") && it.length() > 44 }
    }

    fun restore(row: LocalRecording, file: File) = synchronized(lock) {
        require(validId(row.id) && row.state == RecordingUploadState.UPLOADED && row.size == file.length())
        if (original(row.id) == null) {
            val target = File(directory, "cloud_${row.id}.wav")
            // Also persist the owner-scoped metadata for recordings from a different device.
            save(row.copy(localAudio = null))
            check(file.renameTo(target))
            save(row.copy(localAudio = null, downloadedAt = System.currentTimeMillis()))
            updated()
        }
    }

    // Capture in progress may still be a .part file and absent from items().
    fun uploadedForDeletion(lessons: Set<String>, capturing: String?): List<String> = synchronized(lock) {
        val rows = items().filter { it.lessonId in lessons }
        check(capturing == null || read(capturing)?.lessonId !in lessons) {
            "本课程正在录音，请先结束录音并上传原声。"
        }
        check(rows.all { it.state == RecordingUploadState.UPLOADED }) {
            "本课程还有未上传的原声。请在录音详情中完成上传后再删除课程。"
        }
        rows.map { it.id }
    }

    fun detachArchived(id: String, purged: Boolean = false) = synchronized(lock) {
        check(validId(id))
        val current = read(id) ?: return@synchronized
        if (current.state != RecordingUploadState.UPLOADED) return@synchronized
        if (purged && original(id) == null) {
            metadata(id).delete()
            updated()
        } else if (current.lessonId != null) {
            // Keep the WAV, its title, marks and upload receipt. It must not be uploaded again.
            save(current.copy(lessonId = null))
        }
    }

    fun items(): List<LocalRecording> = synchronized(lock) {
        val rows = audio().mapNotNull(::row).associateByTo(mutableMapOf()) { it.id }
        for (file in directory.listFiles().orEmpty()) {
            if (!file.name.endsWith(SUFFIX)) continue
            val id = file.name.removeSuffix(SUFFIX)
            if (!validId(id) || id in rows) continue
            read(id)?.takeIf { it.state == RecordingUploadState.UPLOADED }?.let { rows[id] = it }
        }
        rows.values.sortedByDescending { it.createdAt }
    }

    // Only on explicit request. Preserve rejected pages locally for correction, never lose the audio.
    fun deferPages(id: String): Boolean = synchronized(lock) {
        val row = audio().asSequence().mapNotNull(::row).find { it.id == id } ?: return false
        if (row.state != RecordingUploadState.FAILED || row.pageMarks.isEmpty()) return false
        save(row.copy(state = RecordingUploadState.SAVED, pagesPending = true, message = null))
        true
    }

    fun associate(id: String, lesson: String, course: String): Boolean = synchronized(lock) {
        val row = audio().asSequence().mapNotNull(::row).find { it.id == id } ?: return false
        // An archived upload also has no lesson. Never requeue it from a stale picker.
        if (row.lessonId != null || row.state != RecordingUploadState.UNASSIGNED) return false
        save(row.copy(lessonId = lesson, course = course, state = RecordingUploadState.SAVED))
        true
    }
}
