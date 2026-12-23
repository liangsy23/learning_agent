package dev.learning.agent

import java.util.UUID
import org.junit.Assert.*
import org.junit.Test

class LessonTapTest {
    private val recording = UUID.randomUUID().toString()
    private val asset = UUID.randomUUID().toString()

    @Test fun markClockCountsOnlyCommittedMonoSamples() {
        assertEquals(0L, recordedOffsetMs(44))
        assertEquals(0L, recordedOffsetMs(44 + 31))
        assertEquals(1L, recordedOffsetMs(44 + 32))
        // The last tap arrived 5283 ms after startup, but the WAV ended at 5248 ms.
        assertEquals(5248L, recordedOffsetMs(44 + 5248L * 32))
        assertEquals(59999L, recordedOffsetMs(44 + 60000L * 32 - 1))
    }

    @Test fun rapidPageChangesDoNotCoalesceAndRetriesAreStable() {
        val first = LessonTap.at(recording, 59999L, asset, 12)
        val second = LessonTap.at(recording, 59999L, asset, 13)
        assertNotEquals(first.id, second.id)
        assertEquals(59999L, first.offsetMs)
        assertEquals(asset, second.revision)
        val pair = listOf(first).addTap(recording, second)
        assertEquals(listOf(12,13), pair.map { it.page })
        assertEquals(pair, pair.addTap(recording, first))
        assertThrows(IllegalArgumentException::class.java) {
            pair.addTap(recording, first.copy(page = 15))
        }
    }

    @Test fun differentCaptureOrInvalidPageDoesNotChangeTheSavedList() {
        val first = LessonTap.at(recording, 0, asset, 1)
        assertThrows(IllegalArgumentException::class.java) {
            emptyList<LessonTap>().addTap(UUID.randomUUID().toString(), first)
        }
        assertThrows(IllegalArgumentException::class.java) { LessonTap.at(recording, 0, asset, 0) }
        val full = List(64) { first.copy(id = UUID.randomUUID().toString()) }
        assertThrows(IllegalArgumentException::class.java) { full.addTap(recording, first) }
        assertEquals(64, full.size)
    }
}
