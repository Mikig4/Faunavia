package it.faunavia.app

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.scale
import androidx.compose.ui.graphics.vector.PathParser
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

internal object FaunaviaColors {
    val Background = Color(0xFFFAF8F1)
    val Green = Color(0xFF12635B)
    val Navigation = Color(0xFFFFFEFA)
    val Ink = Color(0xFF172F30)
    val Muted = Color(0xFF536664)
    val Mint = Color(0xFFD7F0D8)
    val Apricot = Color(0xFFFFCE99)
    val Rule = Color(0xFFD6DED6)
    val Error = Color(0xFFA42D29)
}

internal enum class FieldIcon(val outline: String) {
    Compass("M12 2 A10 10 0 1 1 11.99 2 Z M16.6 7.4 L13.7 13.7 L7.4 16.6 L10.3 10.3 Z"),
    Journal("M5 3 H18 Q20 3 20 5 V21 H6 Q3 21 3 18 V6 Q3 3 5 3 Z M7 3 V17 M4 18 Q4 17 6 17 H20 M10.5 8 H16 M10.5 11 H14"),
    Search("M10.5 3 A7.5 7.5 0 1 1 10.49 3 Z M16 16 L21 21"),
    Sliders("M3 7 H9 M14 7 H21 M3 17 H14 M19 17 H21 M9 4 H14 V10 H9 Z M14 14 H19 V20 H14 Z"),
    Camera("M3 7 H7 L9 4 H15 L17 7 H21 V20 H3 Z M12 9 A4 4 0 1 1 11.99 9 Z"),
    Map("M2 5 L8 3 L16 6 L22 4 V19 L16 21 L8 18 L2 20 Z M8 3 V18 M16 6 V21"),
    Sound("M2 10 V14 M6 6 V18 M10 2 V22 M14 8 V16 M18 5 V19 M22 10 V14"),
    Plus("M12 5 V19 M5 12 H19"),
    Chevron("M9 5 L16 12 L9 19"),
    Back("M15 5 L8 12 L15 19"),
    Bookmark("M6 3 H18 V21 L12 17 L6 21 Z"),
}

@Composable
internal fun FieldGlyph(icon: FieldIcon, modifier: Modifier = Modifier, color: Color = FaunaviaColors.Green) {
    val path = remember(icon) { PathParser().parsePathString(icon.outline).toPath() }
    Canvas(modifier.size(22.dp)) {
        scale(size.width / 24f, size.height / 24f, pivot = Offset.Zero) {
            drawPath(path, color, style = Stroke(width = 1.8f, cap = StrokeCap.Round, join = StrokeJoin.Round))
        }
    }
}

@Composable
internal fun FaunaviaHeader(title: String, titleTag: String) {
    Row(Modifier.fillMaxWidth().background(FaunaviaColors.Background)
        .padding(horizontal = 20.dp, vertical = 12.dp), verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f)) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                FieldGlyph(FieldIcon.Compass, modifier = Modifier.size(16.dp))
                Text("Faunavia", color = FaunaviaColors.Green, fontSize = 14.sp, fontWeight = FontWeight.Bold)
            }
            Text(title, modifier = Modifier.testTag(titleTag).semantics { heading() },
                style = MaterialTheme.typography.headlineLarge, color = FaunaviaColors.Ink)
        }
    }
}

@Composable
internal fun FieldIconDisc(icon: FieldIcon, tint: Color = FaunaviaColors.Mint) {
    Box(Modifier.size(42.dp).background(tint, CircleShape), contentAlignment = Alignment.Center) {
        FieldGlyph(icon, color = FaunaviaColors.Ink)
    }
}
