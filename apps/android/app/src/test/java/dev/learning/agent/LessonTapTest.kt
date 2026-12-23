package dev.learning.agent

import java.util.UUID
import org.junit.Assert.*
import org.junit.Test

class LessonTapTest {
    private val recording = UUID.randomUUID().toString()
    private val asset = UUID.randomUUID().toString()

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
