package dev.learning.agent

import android.os.Build
import android.view.WindowInsets
import android.view.WindowManager
import android.view.ViewTreeObserver
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.runtime.*
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalView

/** Floating dialogs can consume Compose insets while still covering navigation.
 * Pad only the overlap with actual system bars, using the dialog's screen bounds.
 */
@Composable internal fun agentDialogPadding():PaddingValues{
    val view=LocalView.current;val density=LocalDensity.current
    var pixels by remember(view){mutableStateOf(listOf(0,0,0,0))}
    DisposableEffect(view){
        val listener=ViewTreeObserver.OnGlobalLayoutListener{
            val position=IntArray(2);view.getLocationOnScreen(position)
            if(Build.VERSION.SDK_INT>=30){
                val metrics=view.context.getSystemService(WindowManager::class.java).currentWindowMetrics
                val bars=metrics.windowInsets.getInsetsIgnoringVisibility(WindowInsets.Type.systemBars() or WindowInsets.Type.displayCutout())
                pixels=listOf((bars.left-position[0]).coerceAtLeast(0),(bars.top-position[1]).coerceAtLeast(0),
                    (position[0]+view.width-(metrics.bounds.width()-bars.right)).coerceAtLeast(0),
                    (position[1]+view.height-(metrics.bounds.height()-bars.bottom)).coerceAtLeast(0))
            }else{
                @Suppress("DEPRECATION")
                val bottom=view.rootWindowInsets?.stableInsetBottom?:0
                pixels=listOf(0,0,0,bottom)
            }
        }
        view.viewTreeObserver.addOnGlobalLayoutListener(listener)
        onDispose{view.viewTreeObserver.removeOnGlobalLayoutListener(listener)}
    }
    return with(density){PaddingValues(pixels[0].toDp(),pixels[1].toDp(),pixels[2].toDp(),pixels[3].toDp())}
}
