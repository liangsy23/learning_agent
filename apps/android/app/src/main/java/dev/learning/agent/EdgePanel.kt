package dev.learning.agent

import androidx.compose.foundation.background
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties

/** Keep the route mounted. The body gets bounded space so editors and lists can scroll. */
@Composable
internal fun EdgePanel(
    onDismissRequest: () -> Unit,
    confirmButton: @Composable () -> Unit,
    dismissButton: (@Composable () -> Unit)? = null,
    title: (@Composable () -> Unit)? = null,
    text: (@Composable () -> Unit)? = null
) {
    Dialog(onDismissRequest, properties=DialogProperties(usePlatformDefaultWidth=false)) {
        BoxWithConstraints(Modifier.fillMaxSize().imePadding()) {
            val phone=maxWidth<600.dp
            Box(Modifier.matchParentSize().pointerInput(onDismissRequest){detectTapGestures{onDismissRequest()}})
            val placement=if(phone) Modifier.align(Alignment.BottomCenter).fillMaxWidth().heightIn(max=maxHeight*.94f)
                else Modifier.align(Alignment.CenterEnd).width(440.dp).fillMaxHeight()
            Surface(placement,shape=androidx.compose.foundation.shape.RoundedCornerShape(
                topStart=20.dp,topEnd=if(phone)20.dp else 0.dp,bottomStart=if(phone)0.dp else 20.dp),
                color=MaterialTheme.colorScheme.surface) {
                Column(Modifier.systemBarsPadding().padding(horizontal=20.dp,vertical=12.dp)) {
                    Row(Modifier.fillMaxWidth().padding(bottom=10.dp),verticalAlignment=Alignment.CenterVertically){
                        Box(Modifier.weight(1f)){ProvideTextStyle(MaterialTheme.typography.titleMedium){title?.invoke()}}
                        CalmIcon("close","关闭",onDismissRequest)
                    }
                    Column(Modifier.weight(1f,fill=!phone).fillMaxWidth()){text?.invoke()}
                    Row(Modifier.fillMaxWidth().padding(top=10.dp),verticalAlignment=Alignment.CenterVertically,
                        horizontalArrangement=Arrangement.End){dismissButton?.invoke();confirmButton()}
                }
            }
        }
    }
}
