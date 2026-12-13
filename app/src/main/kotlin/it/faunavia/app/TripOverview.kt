package it.faunavia.app

import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import it.faunavia.domain.Trip
import java.time.format.DateTimeFormatter
import java.util.Locale

private val month = DateTimeFormatter.ofPattern("MMM", Locale.ITALIAN)
private val day = DateTimeFormatter.ofPattern("d MMM uuuu", Locale.ITALIAN)

@Composable
internal fun TripCover(enabled: Boolean, onNew: () -> Unit) {
    Box(Modifier.fillMaxWidth().testTag("trip-cover").clip(MaterialTheme.shapes.large).background(FaunaviaColors.Ink)) {
        Image(painterResource(R.drawable.river_cover), contentDescription = null,
            modifier = Modifier.matchParentSize(), contentScale = ContentScale.Crop, alignment = Alignment.CenterEnd)
        Column(Modifier.fillMaxWidth().padding(20.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                FieldGlyph(FieldIcon.Compass, Modifier.size(18.dp), FaunaviaColors.Mint)
                Text("Faunavia", color = Color.White, style = MaterialTheme.typography.labelLarge)
            }
            Text("Viaggi", color = Color.White, style = MaterialTheme.typography.headlineLarge,
                fontSize = 42.sp, modifier = Modifier.testTag("screen-title-trips").semantics { heading() })
            Button(onClick = onNew, enabled = enabled, modifier = Modifier.testTag("trip-new"),
                colors = ButtonDefaults.buttonColors(containerColor = FaunaviaColors.Apricot, contentColor = FaunaviaColors.Ink)) {
                FieldGlyph(FieldIcon.Plus, Modifier.size(17.dp), FaunaviaColors.Ink)
                Spacer(Modifier.width(6.dp))
                Text("Nuovo viaggio")
            }
        }
    }
}

@Composable
internal fun TripListRow(trip: Trip, onOpen: () -> Unit) {
    Row(Modifier.fillMaxWidth().clip(MaterialTheme.shapes.medium).background(FaunaviaColors.Navigation)
        .clickable(role = Role.Button, onClick = onOpen).testTag("trip-select-${trip.id}").padding(12.dp),
        horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.widthIn(min = 52.dp).background(FaunaviaColors.Mint, RoundedCornerShape(8.dp))
            .padding(horizontal = 8.dp, vertical = 6.dp), horizontalAlignment = Alignment.CenterHorizontally) {
            Text(trip.startsOn.dayOfMonth.toString(), style = MaterialTheme.typography.titleLarge, color = FaunaviaColors.Ink)
            Text(trip.startsOn.format(month).uppercase(Locale.ITALIAN), style = MaterialTheme.typography.labelSmall,
                color = FaunaviaColors.Green)
        }
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
            Text(trip.name, fontWeight = FontWeight.Bold, color = FaunaviaColors.Ink)
            if (trip.name != trip.destination.name) Text(trip.destination.name, color = FaunaviaColors.Muted,
                style = MaterialTheme.typography.bodyMedium)
            Text(if (trip.startsOn == trip.endsOn) trip.startsOn.format(day)
                else "${trip.startsOn.format(day)} – ${trip.endsOn.format(day)}",
                color = FaunaviaColors.Muted, style = MaterialTheme.typography.labelMedium)
        }
        FieldGlyph(FieldIcon.Chevron, modifier = Modifier.size(18.dp))
    }
}

@Composable
internal fun FieldAction(icon: FieldIcon, label: String, tag: String, onClick: () -> Unit) {
    Row(Modifier.fillMaxWidth().clickable(role = Role.Button, onClick = onClick).testTag(tag)
        .padding(vertical = 7.dp), horizontalArrangement = Arrangement.spacedBy(12.dp),
        verticalAlignment = Alignment.CenterVertically) {
        FieldIconDisc(icon, if (icon == FieldIcon.Camera) FaunaviaColors.Apricot else FaunaviaColors.Mint)
        Text(label, Modifier.weight(1f), color = FaunaviaColors.Ink, fontWeight = FontWeight.Medium)
        FieldGlyph(FieldIcon.Chevron, modifier = Modifier.size(16.dp))
    }
}
