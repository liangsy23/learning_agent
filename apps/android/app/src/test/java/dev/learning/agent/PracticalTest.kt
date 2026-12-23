package dev.learning.agent

import org.junit.Assert.*
import org.junit.Test

class PracticalTest {
    @Test fun repeatOnlyTheSameCommand() {
        val first = ExperimentInput(1,"predict",mapOf("match" to false,"direction" to "positive"),"none","思路")
        val key = first.receipt(null)
        assertSame(key,first.receipt(key))
        assertNotEquals(key.id,first.copy(revision=2).receipt(key).id)
        assertNotEquals(key.id,first.copy(kind="grade").receipt(key).id)
        assertNotEquals(key.id,first.copy(values=mapOf("match" to true)).receipt(key).id)
        assertNotEquals(key.id,first.copy(assistance="guess").receipt(key).id)
    }

    @Test fun pulseCursorsHaveTemporalOrder() {
        assertEquals(.8,pulseTime(.3125,-.2,3.0),.0001)
        assertEquals(-.2,pulseTime(-2.0,-.2,3.0),.0001)
        assertEquals(listOf(0.0,.8),nextCursor(listOf(0.0),.8))
        assertEquals(listOf(.1),nextCursor(listOf(.8),.1))
        assertEquals(listOf(.2),nextCursor(listOf(0.0,.8),.2))
        assertEquals("30 − j40", complexLabel(30.0,-40.0))
        assertEquals("1.667",labNumber(5.0/3))
    }
}
