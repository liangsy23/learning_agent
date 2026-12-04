package dev.learning.agent

import androidx.compose.ui.text.style.TextAlign
import org.junit.Assert.*
import org.junit.Test

class MarkdownTableTest {
    @Test fun escapedPipesAndInlineCodeStayInTheirCells() {
        assertEquals(listOf("a|b", "`x|y`"), markdownCells("| a\\|b | `x|y` |"))
    }
    @Test fun alignmentAndIncompleteRowsAreHandled() {
        val table = parseMarkdownTable(listOf("| 内容 | 状态 |", "| :--- | ---: |", "| 已整理 |", "| 笔记 | 完成 |"))!!
        assertEquals(listOf(TextAlign.Start, TextAlign.End), table.alignment)
        assertEquals(listOf("已整理", ""), table.rows[1])
        assertEquals(3, table.rows.size)
    }
    @Test fun ordinaryTextAndMismatchedColumnsAreNotTables() {
        assertNull(parseMarkdownTable(listOf("ordinary paragraph", "---")))
        assertNull(parseMarkdownTable(listOf("a | b", "---")))
    }
}
