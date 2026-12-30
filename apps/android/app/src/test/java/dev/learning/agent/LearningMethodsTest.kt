package dev.learning.agent

import org.junit.Assert.*
import org.junit.Test

class LearningMethodsTest {
    @Test fun examCountsFollowQuestionKindsAndExcludeQuestionNumbers() {
        assertEquals("15" to "2 题 · 计算",examPlan("第九章，只考两道计算，15 分钟"))
        assertEquals("30" to "5 题 · 单选 2 题、计算 3 题",examPlan("参考第 8 题，单选 2 题，三道计算"))
        assertEquals("30" to "按时长组卷 · 判断",examPlan("按第 7 题的难度出判断题"))
    }

    @Test fun waveUsesCorrectedConditionsAndRejectsInvalidChanges() {
        val state=WaveTrial(50.0,75.0,3.0)
        assertEquals(.6,state.reflected,1e-8)
        assertEquals(-1.0,state.adjust("把负载改成 25 Ω")!!.reflected,1e-8)
        assertNull(state.adjust("把负载改成 1100 Ω"))
        assertEquals(75.0,WaveTrial.terms("负载 50 Ω，负载改为 75 Ω")["zl"]!!,0.0)
        assertEquals(3.0,WaveTrial.terms("V⁺ = 3 V")["voltage"]!!,0.0)
        assertTrue(WaveTrial.terms("负载 100 kΩ，入射电压 3 mV").isEmpty())
    }

    @Test fun routesAreUniqueAndPlanningStaysInChat() {
        val modes = LearningMode.entries
        assertEquals(modes.size, modes.distinctBy { it.label }.size)
        assertEquals("deeptutor", LearningMode.Research.engine)
        assertEquals("deep_research", LearningMode.Research.capability)
        assertEquals("deeptutor", LearningMode.Visual.engine)
        assertEquals("visualize", LearningMode.Visual.capability)
        assertEquals(1, modes.count { it.capability == "visualize" })
        assertEquals(1, modes.count { it.capability == "deep_research" })
        assertEquals("qwenpaw", LearningMode.Exam.engine)
        assertEquals("exam", LearningMode.Exam.method)
        assertNull(LearningMode.Exam.inputError(false, true, false))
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
