package dev.learning.agent

import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.CollectionInfo
import androidx.compose.ui.semantics.CollectionItemInfo
import androidx.compose.ui.semantics.collectionInfo
import androidx.compose.ui.semantics.collectionItemInfo
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

internal data class MarkdownTable(val rows: List<List<String>>, val alignment: List<TextAlign>)

private val tableMath = Regex("""\$(?!\$)([^$\n]+)\$|\\\(([^\n]+?)\\\)""")

internal fun markdownCells(line: String): List<String> {
    val source = line.trim()
    val cells = mutableListOf<String>()
    val cell = StringBuilder()
    var code = false
    var i = 0
    while (i < source.length) {
        val c = source[i]
        when {
            c == '\\' && i + 1 < source.length && source[i + 1] == '|' -> { cell.append('|'); i++ }
            c == '`' -> { code = !code; cell.append(c) }
            c == '|' && !code -> { cells.add(cell.toString().trim()); cell.clear() }
            else -> cell.append(c)
        }
        i++
    }
    cells.add(cell.toString().trim())
    if (source.startsWith('|') && cells.firstOrNull() == "") cells.removeAt(0)
    if (source.endsWith('|') && cells.size > 1 && cells.last() == "") cells.removeAt(cells.lastIndex)
    return cells
}

internal fun parseMarkdownTable(lines: List<String>): MarkdownTable? {
    if (lines.size < 2 || '|' !in lines[0]) return null
    val header = markdownCells(lines[0])
    val separators = markdownCells(lines[1])
    if (header.isEmpty() || separators.size != header.size || separators.any { !it.matches(Regex(":?-{3,}:?")) }) return null
    val alignment = separators.map {
        when { it.startsWith(':') && it.endsWith(':') -> TextAlign.Center; it.endsWith(':') -> TextAlign.End; else -> TextAlign.Start }
    }
    val rows = listOf(header) + lines.drop(2).map { row ->
        val values = markdownCells(row)
        List(header.size) { values.getOrElse(it) { "" } }
    }
    return MarkdownTable(rows, alignment)
}

@Composable
internal fun LearningTable(content: String, inline: (String) -> AnnotatedString) {
    val table = remember(content) { parseMarkdownTable(content.lines()) } ?: return
    BoxWithConstraints(Modifier.fillMaxWidth()) {
        val columns = table.alignment.size
        val tableWidth = maxOf(maxWidth, (if (columns <= 2) 132.dp else 144.dp) * columns)
        Column(Modifier.fillMaxWidth().horizontalScroll(rememberScrollState())) {
            Column(Modifier.width(tableWidth).semantics { collectionInfo = CollectionInfo(table.rows.size, columns) }) {
                table.rows.forEachIndexed { rowIndex, row ->
                    Row(Modifier.fillMaxWidth()) {
                        row.forEachIndexed { col, cell ->
                            // Give labels room without taking half the width
                            // away from the actual answer in two-column tables.
                            val width = if (columns == 2) {
                                val labelWidth = minOf(tableWidth * .4f, maxOf(112.dp, tableWidth * .3f))
                                if (col == 0) labelWidth else tableWidth - labelWidth
                            } else tableWidth / columns
                            val cellModifier = Modifier.width(width).padding(horizontal = 8.dp, vertical = 11.dp)
                                .semantics { collectionItemInfo = CollectionItemInfo(rowIndex, 1, col, 1) }
                            if (tableMath.containsMatchIn(cell)) {
                                FormulaView(cell, inline = true, modifier = cellModifier)
                            } else Text(inline(cell), fontSize = 16.sp, lineHeight = 27.sp,
                                fontWeight = if (rowIndex == 0) FontWeight.SemiBold else FontWeight.Normal,
                                textAlign = table.alignment[col],
                                modifier = cellModifier)
                        }
                    }
                    if (rowIndex < table.rows.lastIndex) HorizontalDivider(color = Color(0xFFE5E7EB), thickness = if (rowIndex == 0) 1.dp else .5.dp)
                }
            }
        }
    }
}
