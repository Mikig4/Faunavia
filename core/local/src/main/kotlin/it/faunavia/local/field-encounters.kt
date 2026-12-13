package it.faunavia.local

import androidx.room.Entity
import androidx.room.ForeignKey
import androidx.room.Index
import androidx.room.PrimaryKey
import it.faunavia.domain.GeoPoint
import java.time.Instant

enum class EncounterKind { SEEN, HEARD, UNKNOWN }

@Entity(tableName = "field_encounters", indices = [Index("draftId"), Index("observationId")], foreignKeys = [
    ForeignKey(entity = UnidentifiedRow::class, parentColumns = ["id"], childColumns = ["draftId"], onDelete = ForeignKey.CASCADE),
    ForeignKey(entity = ObservationRow::class, parentColumns = ["id"], childColumns = ["observationId"], onDelete = ForeignKey.CASCADE),
])
data class FieldEncounter(
    @PrimaryKey val id: String, val draftId: String?, val observationId: String?, val kind: String,
    val capturedAt: String, val latitude: Double?, val longitude: Double?,
    val audioPath: String? = null, val audioSha256: String? = null,
) {
    fun validate() {
        require(id.isNotBlank() && (draftId == null) != (observationId == null))
        EncounterKind.valueOf(kind)
        Instant.parse(capturedAt)
        require((latitude == null) == (longitude == null))
        if (latitude != null) GeoPoint(latitude, requireNotNull(longitude))
        require((audioPath == null) == (audioSha256 == null))
        if (audioPath != null) {
            require(audioPath.matches(Regex("audio/[a-f0-9-]{36}[.]wav")))
            require(requireNotNull(audioSha256).matches(Regex("[a-f0-9]{64}")))
        }
    }
}
