package dev.learning.agent

import org.junit.Assert.*
import org.junit.Test

class LearningMethodsTest {
    @Test fun routesAreUniqueAndExamIsNeverASubmittedTurn() {
        val modes = LearningMode.entries
        assertEquals(modes.size, modes.distinctBy { it.label }.size)
        assertEquals("deeptutor", LearningMode.Research.engine)
        assertEquals("deep_research", LearningMode.Research.capability)
        assertEquals("deeptutor", LearningMode.Visual.engine)
        assertEquals("visualize", LearningMode.Visual.capability)
        assertEquals(1, modes.count { it.capability == "visualize" })
        assertEquals(1, modes.count { it.capability == "deep_research" })
        assertThrows(IllegalStateException::class.java) { LearningMode.Exam.engine }
    }

    @Test fun unsupportedInputsHaveReasonsAndOrdinaryChatRemainsAvailable() {
        for (choice in listOf(LearningMode.Visual, LearningMode.Research)) {
            assertNull(choice.inputError(researchActive = false, imageOnlySelection = false, quoted = false))
            assertNotNull(choice.inputError(researchActive = false, imageOnlySelection = true, quoted = false))
            assertNotNull(choice.inputError(researchActive = true, imageOnlySelection = false, quoted = false))
        }
        assertNull(LearningMode.Auto.inputError(researchActive = true, imageOnlySelection = true, quoted = true))
        assertNotNull(LearningMode.Research.inputError(researchActive = false, imageOnlySelection = false, quoted = true))
    }

    @Test fun bothTeachingModesRetainFirstAndLatestAcrossRetries() {
        for (mode in listOf(LearningMode.Feynman, LearningMode.Socratic)) {
            assertTrue(mode.teaching)
            assertEquals("qwenpaw", mode.engine)
            val initial = TeachingSession(requireNotNull(mode.method))
            val first = initial.recorded(initial.id, 1, "first")
            assertSame(first, first.recorded(initial.id, 1, "retry"))
            assertSame(first, first.recorded("unrelated", 2, "another topic"))
            val second = first.recorded(initial.id, 2, "second")
            assertEquals(initial.id, second.id)
            assertEquals("first", second.first)
            assertEquals("second", second.latest)
            assertEquals(2, second.step)
            assertSame(second, second.recorded(initial.id, 1, "older"))
            assertNotEquals(second.id, TeachingSession(second.kind).id)
        }
    }
}
