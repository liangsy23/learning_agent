package dev.learning.agent

import org.junit.Assert.*
import org.junit.Test

class TeachingReceiptTest {
    @Test fun retryCannotSilentlyChangeHelpOrVersion() {
        val first = ProbeInput(1, 0, "看图", "unknown")
        val key = first.receipt(null)
        assertEquals(key, first.receipt(key))
        assertNotEquals(key.id, first.copy(assistance="none").receipt(key).id)
        assertNotEquals(key.id, first.copy(revision=2).receipt(key).id)
        assertNotEquals(key.id, first.copy(choice=3).receipt(key).id)
        assertNotEquals(key.id, first.copy(reason="另一个想法").receipt(key).id)
    }

    @Test fun unknownIsNotAnIndependentAnswer() {
        assertEquals("帮助未标明", evidenceState("unknown"))
        assertEquals("帮助未标明", evidenceState(""))
        assertEquals("受过帮助", evidenceState("assisted"))
        assertEquals("已撤回", evidenceState("withdrawn"))
    }
}
