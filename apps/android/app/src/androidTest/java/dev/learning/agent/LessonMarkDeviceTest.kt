package dev.learning.agent

import androidx.test.platform.app.InstrumentationRegistry
import java.io.File
import java.util.UUID
import org.json.JSONArray
import org.junit.Assert.*
import org.junit.Test

class LessonMarkDeviceTest {
    @Test fun reloadFromAtomicMetadataAndRetry() {
        val ctx = InstrumentationRegistry.getInstrumentation().targetContext
        val directory = File(ctx.cacheDir, "mark-test-" + UUID.randomUUID()).apply { mkdirs() }
        try {
            val rec = UUID.randomUUID().toString()
            val material = UUID.randomUUID().toString()
            val file = File(directory, "draft_$rec.wav").apply { writeBytes(ByteArray(160)) }
            val store = RecordingStore(directory)
            store.save(LocalRecording(rec, null, null, RecordingUploadState.UNASSIGNED,
                createdAt = 1234L, marksMs = listOf(246L)))
            val taps = listOf(LessonTap.at(rec, 720, material, 5), LessonTap.at(rec, 720, material, 6))
            taps.forEach { store.addMark(rec, it.offsetMs, it) }
            val retry = RecordingStore(directory)
            assertTrue(retry.associate(rec, UUID.randomUUID().toString(), "合成课程"))
            val row = requireNotNull(retry.row(file))
            assertEquals(3, row.markCount)
            assertEquals(listOf(246L, 720L), row.offsets)
            assertEquals(taps, JSONArray(row.pageMarks.payload().toString()).objects().map { LessonTap.from(it) })
            assertFalse(retry.deferPages(rec))
            retry.save(row.copy(state = RecordingUploadState.FAILED))
            assertTrue(retry.deferPages(rec))
            val deferred = requireNotNull(retry.row(file))
            assertTrue(deferred.pagesPending)
            assertEquals(row.pageMarks, deferred.pageMarks)
            assertEquals(row.offsets, deferred.offsets)
            retry.save(deferred.copy(state = RecordingUploadState.UPLOADED))
            assertEquals(0, retry.addMark(rec, 1030))
            assertEquals(taps, RecordingStore(directory).row(file)?.pageMarks)
        } finally { directory.deleteRecursively() }
    }
}
