package dev.learning.agent

import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.Alignment
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.text.style.TextOverflow

/** Secondary screens own one header and keep their scrolling content below recording status. */
@Composable
internal fun CalmSecondaryPage(
    title: String,
    back: (() -> Unit)?,
    status: @Composable () -> Unit = {},
    actions: @Composable RowScope.() -> Unit = {},
    content: @Composable () -> Unit,
) {
    Column(Modifier.fillMaxSize()) {
        CalmHeader(title, back, actions = actions)
        status()
        Box(Modifier.weight(1f).fillMaxWidth()) { content() }
    }
}

@Composable
internal fun CalmDivider() = HorizontalDivider(color = Color(0xFFF0F1F3))

@Composable
internal fun CalmSettingRow(title: String, value: String, onClick: () -> Unit) {
    Surface(onClick = onClick, color = Color.Transparent) {
        Row(Modifier.fillMaxWidth().padding(vertical = 17.dp), verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            Text(title, fontSize = 16.sp, modifier = Modifier.weight(1f))
            Text(value, fontSize = 13.sp, color = CalmMuted, maxLines = 1, overflow = TextOverflow.Ellipsis, modifier = Modifier.widthIn(max = 180.dp))
            CalmGlyph("forward", Modifier.size(15.dp))
        }
    }
    CalmDivider()
}
