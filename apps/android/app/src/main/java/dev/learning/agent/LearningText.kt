package dev.learning.agent

import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

private enum class TextBlockKind { PARAGRAPH, HEADING, LIST, FORMULA, CODE, TABLE }

private data class TextBlock(val kind: TextBlockKind, val content: String)

private val heading = Regex("""^#{1,6}\s+(.+)$""")
private val listItem = Regex("""^(?:[-*+]\s+|(\d+[.)])\s+)(.+)$""")
private val inline = Regex("""\*\*([^*\n]+)\*\*|`([^`\n]+)`|\$(?!\$)([^$\n]+)\$|\\\(([^\n]+?)\\\)""")
private val formulaNames = Regex("""\\[a-zA-Z]+""")
private val formulaSymbols = mapOf(
    "alpha" to "α", "beta" to "β", "gamma" to "γ", "delta" to "δ", "Delta" to "Δ",
    "theta" to "θ", "lambda" to "λ", "mu" to "μ", "pi" to "π", "sigma" to "σ",
    "omega" to "ω", "Omega" to "Ω", "epsilon" to "ε", "infty" to "∞",
    "times" to "×", "cdot" to "·", "div" to "÷", "pm" to "±", "leq" to "≤",
    "geq" to "≥", "neq" to "≠", "approx" to "≈", "rightarrow" to "→",
)

private fun formulaText(value: String): String =
    formulaNames.replace(value) { formulaSymbols[it.value.drop(1)] ?: it.value }

internal fun inlineText(value: String): AnnotatedString = buildAnnotatedString {
    var start = 0
    for (match in inline.findAll(value)) {
        append(value.substring(start, match.range.first))
        val bold = match.groups[1]?.value
        val code = match.groups[2]?.value
        if (bold != null) {
            withStyle(SpanStyle(fontWeight = FontWeight.SemiBold)) { append(bold) }
        } else {
            val content = code ?: formulaText(match.groups[3]?.value ?: match.groups[4]!!.value)
            withStyle(SpanStyle(fontFamily = FontFamily.Monospace)) { append(content) }
        }
        start = match.range.last + 1
    }
    append(value.substring(start))
}

private fun textBlocks(text: String): List<TextBlock> = buildList {
    val paragraph = mutableListOf<String>()
    fun flushParagraph() {
        val plain = mutableListOf<String>()
        fun flushPlain() {
            if (plain.isNotEmpty()) { add(TextBlock(TextBlockKind.PARAGRAPH, plain.joinToString("\n"))); plain.clear() }
        }
        var i = 0
        while (i < paragraph.size) {
            if (i + 1 < paragraph.size && parseMarkdownTable(paragraph.subList(i, i + 2)) != null) {
                flushPlain()
                var end = i + 2
                while (end < paragraph.size && '|' in paragraph[end]) end++
                add(TextBlock(TextBlockKind.TABLE, paragraph.subList(i, end).joinToString("\n")))
                i = end
            } else { plain.add(paragraph[i]); i++ }
        }
        flushPlain()
        paragraph.clear()
    }
    var fence: String? = null
    val fenced = mutableListOf<String>()
    fun flushFence() {
        val kind = if (fence == "```") TextBlockKind.CODE else TextBlockKind.FORMULA
        if (fenced.isNotEmpty()) add(TextBlock(kind, fenced.joinToString("\n")))
        fenced.clear()
        fence = null
    }
    for (line in text.lineSequence()) {
        val clean = line.trim()
        val currentFence = fence
        if (currentFence != null) {
            if (clean == currentFence || (currentFence == "```" && clean.startsWith(currentFence))) flushFence()
            else fenced.add(line)
            continue
        }
        val headingMatch = heading.matchEntire(clean)
        val itemMatch = listItem.matchEntire(clean)
        when {
            clean.isEmpty() -> flushParagraph()
            clean.startsWith("```") -> {
                flushParagraph()
                fence = "```"
            }
            clean == "$$" || clean == "\\[" -> {
                flushParagraph()
                fence = if (clean == "$$") "$$" else "\\]"
            }
            clean.length > 4 && clean.startsWith("$$") && clean.endsWith("$$") -> {
                flushParagraph()
                add(TextBlock(TextBlockKind.FORMULA, clean.substring(2, clean.length - 2).trim()))
            }
            clean.length > 4 && clean.startsWith("\\[") && clean.endsWith("\\]") -> {
                flushParagraph()
                add(TextBlock(TextBlockKind.FORMULA, clean.substring(2, clean.length - 2).trim()))
            }
            headingMatch != null -> {
                flushParagraph()
                add(TextBlock(TextBlockKind.HEADING, headingMatch.groupValues[1]))
            }
            itemMatch != null -> {
                flushParagraph()
                val prefix = itemMatch.groupValues[1].ifEmpty { "•" }
                add(TextBlock(TextBlockKind.LIST, "$prefix  " + itemMatch.groupValues[2]))
            }
            else -> paragraph.add(line)
        }
    }
    if (fence != null) flushFence()
    flushParagraph()
}

@Composable
internal fun LearningText(text: String, modifier: Modifier = Modifier, streaming: Boolean = false) {
    val blocks = remember(text,streaming) { textBlocks(if(streaming)stableChatMath(text) else text) }
    val clipboard=androidx.compose.ui.platform.LocalClipboardManager.current
    val bodyStyle = MaterialTheme.typography.bodyLarge.copy(fontSize = 17.sp, lineHeight = 28.sp)
    Column(modifier, verticalArrangement = Arrangement.spacedBy(8.dp)) {
        for (block in blocks) {
            when (block.kind) {
                TextBlockKind.HEADING ->
                    Text(inlineText(block.content), style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.Bold)
                TextBlockKind.LIST ->
                    if (inline.containsMatchIn(block.content) && (block.content.contains('$') || block.content.contains("\\("))) FormulaView(block.content, inline = true, modifier = Modifier.padding(start = 5.dp))
                    else Text(inlineText(block.content), modifier = Modifier.padding(start = 5.dp), style = bodyStyle)
                TextBlockKind.FORMULA -> FormulaView(block.content)
                TextBlockKind.TABLE -> LearningTable(block.content, ::inlineText)
                TextBlockKind.CODE -> Surface(
                    modifier = Modifier.fillMaxWidth(),
                    color = MaterialTheme.colorScheme.surfaceVariant,
                    shape = RoundedCornerShape(8.dp),
                ) {
                    Column {
                    TextButton(onClick={clipboard.setText(AnnotatedString(block.content))},
                        modifier=Modifier.align(androidx.compose.ui.Alignment.End)){ Text("复制代码") }
                    Text(
                        block.content,
                        modifier = Modifier.horizontalScroll(rememberScrollState()).padding(horizontal = 12.dp, vertical = 9.dp),
                        style = MaterialTheme.typography.bodyMedium,
                        fontFamily = FontFamily.Monospace,
                    )
                    }
                }
                TextBlockKind.PARAGRAPH ->
                    if (inline.containsMatchIn(block.content) && (block.content.contains('$') || block.content.contains("\\("))) FormulaView(block.content, inline = true)
                    else Text(inlineText(block.content), style = bodyStyle)
            }
        }
    }
}

private val mathDelimiter=Regex("""```|`|\\[()\[\]$]|\$\$|\$""")
internal fun stableChatMath(text:String):String {
    var close=""
    var start=-1
    for (match in mathDelimiter.findAll(text)) {
        val token=match.value
        if(close.isNotEmpty()){
            if(token==close) {close="";start=-1}
            continue
        }
        if(token in setOf("\\$","\\)","\\]"))continue
        close=when(token){"\\("->"\\)";"\\["->"\\]";else->token}
        start=match.range.first
    }
    return if(start<0 || close.startsWith("`"))text else text.take(start)+" …"
}
