package dev.learning.agent

import org.junit.Assert.*
import org.junit.Test

class CalmPresentationTest {
    @Test fun suppressOnlyTheDuplicateClassroomSuggestionOnFollow() {
        val active=setOf("recording-a")
        assertTrue(suppressedDoubt(NextPlace.Follow,"doubt","recording-a",active))
        assertTrue(suppressedDoubt(NextPlace.Follow,"doubt","recording-a",null))
        assertFalse(suppressedDoubt(NextPlace.Follow,"doubt","recording-a",emptySet()))
        assertFalse(suppressedDoubt(NextPlace.Follow,"doubt","recording-b",active))
        assertFalse(suppressedDoubt(NextPlace.Follow,"doubt",null,active))
        assertFalse(suppressedDoubt(NextPlace.Follow,"reading","recording-a",active))
        assertFalse(suppressedDoubt(NextPlace.Manual,"doubt","recording-a",active))
        assertFalse(suppressedDoubt(NextPlace.Welcome,"doubt","recording-a",active))
    }

    @Test fun longSearchAndPreviewShowTheTermWithoutFormulaSource() {
        val preview=searchPreview("背景".repeat(160)+" **微波** 实验中的微波", "微波")
        assertTrue(preview.text.indexOf("微波") in 0..16)
        assertFalse(preview.text.contains("**"))
        assertEquals(2,preview.spanStyles.size)
        assertEquals("反射系数 〔公式〕",noteSummary("## **反射系数**\n\\[\\frac{1}{2}\\]"))
        assertEquals("文字 〔公式〕",noteSummary("文字 \\boxed{\\frac{1}{2}}"))
    }

    @Test fun timestampMatchesPlayerForLongRecordings() {
        assertEquals("00:00",recordingClock(-1))
        assertEquals("01:01",recordingClock(61_001))
        assertEquals("1:26:33",recordingClock(5_193_000))
    }
}
