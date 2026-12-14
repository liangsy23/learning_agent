package dev.learning.agent

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import org.json.JSONObject

private val graphInk = Color(0xFF203B60)
private val graphConnector = Color(0xFF91B2DE)

/** Each edge is drawn exactly once. Shared targets and cycles retain their
 * original arrow, but a target's outgoing edges are only expanded once.
 * Original indices, rather than screen order, own the answers and saved notes.
 */
internal data class RelationBranch(val label: String, val edge: Int?, val children: List<RelationBranch>)

internal fun relationForest(edges: List<JSONObject>, focus: String, filter: String = ""): List<RelationBranch> {
    val visible = edges.indices.filter { i ->
        filter.isBlank() || edges[i].getString("start") == filter || edges[i].getString("end") == filter
    }
    val outgoing = visible.groupBy { edges[it].getString("start") }
    val targets = visible.map { edges[it].getString("end") }.toSet()
    val visited = mutableSetOf<String>()
    fun expand(node: String, via: Int?): RelationBranch {
        val children = if (visited.add(node)) outgoing[node].orEmpty().map { i ->
            expand(edges[i].getString("end"), i)
        } else emptyList()
        return RelationBranch(node, via, children)
    }
    // Show the focal component first even when its nodes form a cycle.
    // Within a component, start upstream so the same branch isn't split.
    val main = mutableSetOf(filter.ifBlank { focus })
    do {
        val before = main.size
        for (i in visible) {
            val a = edges[i].getString("start")
            val b = edges[i].getString("end")
            if (a in main || b in main) { main.add(a); main.add(b) }
        }
    } while (main.size > before)
    val ordered = outgoing.keys.sortedWith(compareBy<String> { it !in main }
        .thenBy { it in targets }.thenBy { it != focus }.thenByDescending { outgoing[it]?.size ?: 0 })
    return buildList {
        for (root in ordered) if (root !in visited) add(expand(root, null))
    }
}

@Composable
internal fun ViewRelations(edges: List<JSONObject>, show: () -> Unit) {
    val count = edges.flatMap { listOf(it.getString("start"), it.getString("end")) }.distinct().size
    Surface(onClick = show, modifier = Modifier.fillMaxWidth().testTag("open-map"),
        color = Color(0xFFEDF4FF), shape = RoundedCornerShape(13.dp)) {
        Row(Modifier.padding(horizontal = 14.dp, vertical = 12.dp),
            verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            Canvas(Modifier.size(26.dp)) {
                val root = Offset(size.width * .16f, center.y)
                for (fraction in listOf(.18f, .82f)) {
                    val end = Offset(size.width * .84f, size.height * fraction)
                    drawLine(graphConnector, root, end, strokeWidth = 2.dp.toPx())
                    drawCircle(CalmBlue, radius = 3.3.dp.toPx(), center = end)
                }
                drawCircle(graphInk, radius = 4.dp.toPx(), center = root)
            }
            Text("$count 个概念 · ${edges.size} 条关系", Modifier.weight(1f), fontSize = 14.sp, color = graphInk)
            Text("查看全图", color = CalmBlue, fontWeight = FontWeight.Medium, fontSize = 15.sp)
        }
    }
}

@Composable
internal fun RelationMap(edges: List<JSONObject>, focus: String, current: Int, marks: JSONObject?,
                         select: (Int) -> Unit) {
    var subject by rememberSaveable { mutableStateOf("") }
    var expanded by remember { mutableStateOf(false) }
    val concepts = edges.flatMap { listOf(it.getString("start"), it.getString("end")) }.distinct()
    val tree = relationForest(edges, focus, subject)
    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        Box(Modifier.weight(1f)) {
            OutlinedButton(onClick = { expanded = true }, modifier = Modifier.testTag("map-concepts")) {
                Text(subject.ifBlank { "全部 ${concepts.size} 个概念" } + "  ▾")
            }
            DropdownMenu(expanded, onDismissRequest = { expanded = false }) {
                (listOf("") + concepts).forEach { label ->
                    DropdownMenuItem(text = { Text(label.ifBlank { "全部概念" }) },
                        onClick = { subject = label; expanded = false })
                }
            }
        }
        if (subject.isNotBlank()) TextButton(onClick = { subject = "" }) { Text("回到全图") }
    }
    Text("点一条关系，查看原句或考考自己。", color = CalmMuted, fontSize = 14.sp)
    for (root in tree) {
        Column(Modifier.fillMaxWidth().testTag("map-root")) {
            Surface(shape = RoundedCornerShape(12.dp), color = graphInk) {
                Text(root.label, color = Color.White, fontSize = 16.sp, lineHeight = 23.sp,
                    fontWeight = FontWeight.SemiBold, modifier = Modifier.padding(horizontal = 16.dp, vertical = 10.dp))
            }
            RelationChildren(root, edges, current, marks, 0, select)
        }
    }
}

@Composable
private fun RelationChildren(node: RelationBranch, edges: List<JSONObject>, current: Int, marks: JSONObject?,
                             depth: Int, select: (Int) -> Unit) {
    // Parent labels and descendants wrap in ordinary layout. Branch lengths
    // follow the measured text height and the system font scale.
    val inset = when { depth == 0 -> 24.dp; depth < 3 -> 18.dp; else -> 10.dp }
    node.children.forEachIndexed { position, child ->
        val index = requireNotNull(child.edge)
        val last = position == node.children.lastIndex
        val active = current == index
        val mark = marks?.optionalText(index.toString())
        Column(Modifier.fillMaxWidth().drawBehind {
            val x = inset.toPx() * .42f
            val y = 34.dp.toPx()
            val radius = minOf(7.dp.toPx(), x)
            val line = Path().apply {
                moveTo(x, 0f)
                lineTo(x, y - radius)
                quadraticTo(x, y, x + radius, y)
                lineTo(inset.toPx(), y)
                if (!last) {
                    moveTo(x, y - radius)
                    lineTo(x, size.height)
                }
            }
            drawPath(line, if (active) CalmBlue else graphConnector, style = Stroke(1.6.dp.toPx()))
        }.padding(start = inset, top = 9.dp)) {
            Surface(onClick = { select(index) }, modifier = Modifier.fillMaxWidth().testTag("map-edge-$index"),
                color = if (active) Color(0xFFECF4FF) else Color.White, shape = RoundedCornerShape(12.dp),
                border = BorderStroke(1.dp, if (active) CalmBlue else Color(0xFFD7E2EF))) {
                Column(Modifier.padding(horizontal = 13.dp, vertical = 10.dp)) {
                    Text(edges[index].getString("relation") + "  →", color = CalmBlue, fontSize = 14.sp)
                    Text(child.label, color = graphInk, fontWeight = FontWeight.SemiBold,
                        fontSize = 16.sp, lineHeight = 23.sp)
                    if (mark != null) Text(mark, fontSize = 13.sp,
                        color = if (mark == "上次答对") Color(0xFF23654D) else Color(0xFF895112))
                }
            }
            if (child.children.isNotEmpty()) RelationChildren(child, edges, current, marks, depth + 1, select)
        }
    }
}
