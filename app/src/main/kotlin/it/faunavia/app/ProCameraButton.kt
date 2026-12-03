package it.faunavia.app

import android.content.ActivityNotFoundException
import android.content.Intent
import android.provider.MediaStore
import androidx.compose.foundation.layout.Column
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag

@Composable
internal fun ProCameraButton(enabled: Boolean = true, onOpened: () -> Unit = {}) {
    val context = LocalContext.current
    var unavailable by rememberSaveable { mutableStateOf(false) }
    Column {
        OutlinedButton(onClick = {
            unavailable = try {
                context.startActivity(Intent(MediaStore.INTENT_ACTION_STILL_IMAGE_CAMERA))
                false
            } catch (_: ActivityNotFoundException) {
                true
            } catch (_: SecurityException) {
                true
            }
            if (!unavailable) onOpened()
        }, enabled = enabled, modifier = Modifier.testTag("pro-camera")) { Text("Fotocamera Pro") }
        if (unavailable) Text("Impossibile aprire la fotocamera del telefono. Riprova.",
            color = MaterialTheme.colorScheme.error, modifier = Modifier.testTag("pro-camera-error"))
    }
}
