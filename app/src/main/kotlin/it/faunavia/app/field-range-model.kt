package it.faunavia.app

import ai.onnxruntime.OnnxTensor
import ai.onnxruntime.OrtEnvironment
import ai.onnxruntime.OrtSession
import android.content.res.AssetManager
import it.faunavia.domain.GeoPoint
import it.faunavia.local.FieldRecord
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId
import kotlin.math.*

/** BirdNET uses four bins per month, not ISO calendar weeks. */
internal fun fieldWeek(date: LocalDate): Int = (date.monthValue - 1) * 4 + minOf(4, (date.dayOfMonth - 1) / 7 + 1)

internal fun localHistory(point: GeoPoint, records: List<FieldRecord>): Set<String> =
    nearbyRecords(point, records).map { speciesKey(it.scientificName) }.toSet()

private fun nearbyRecords(point: GeoPoint, records: List<FieldRecord>): Sequence<FieldRecord> {
    val lat = Math.toRadians(point.latitude)
    val limit = sin(10.0 / (2 * 6371.0)).pow(2)
    return records.asSequence().filter {
        val other = Math.toRadians(it.latitude)
        val a = sin((lat - other) / 2).pow(2) + cos(lat) * cos(other) *
            sin(Math.toRadians(point.longitude - it.longitude) / 2).pow(2)
        a <= limit
    }
}

/** Multiple entries from one outing are not independent evidence for a season. */
internal fun fieldHistoryContext(point: GeoPoint, date: LocalDate, records: List<FieldRecord>): FieldContext {
    val local = nearbyRecords(point, records).groupBy { speciesKey(it.scientificName) }
    val seasonal = local.filterValues { entries ->
        entries.asSequence().mapNotNull { record ->
            runCatching { Instant.ofEpochSecond(record.observedEpochSecond).atZone(ZoneId.of(record.zoneId)).toLocalDate() }
                .getOrNull()
        }.filter { day ->
            val distance = abs(day.monthValue - date.monthValue)
            day < date && minOf(distance, 12 - distance) <= 1
        }.distinct().take(2).count() == 2
    }.keys
    return FieldContext(history = local.keys.toSet(), wildlife = WildlifeContext(point, date.monthValue, seasonal))
}

/** One CPU inference per location snapshot, never per frame. Dispose the session after reading. */
internal fun fieldRange(assets: AssetManager, point: GeoPoint, week: Int): Map<String, Float> {
    require(week in 1..48)
    val labels = assets.open("field-call-it.txt").bufferedReader().useLines { lines ->
        lines.map { speciesKey(it.substringBefore('_')) }.toList()
    }
    check(labels.size == 6522)
    val environment = OrtEnvironment.getEnvironment()
    val session = OrtSession.SessionOptions().use { options ->
        options.setIntraOpNumThreads(1)
        options.setInterOpNumThreads(1)
        options.addConfigEntry("session.intra_op.allow_spinning", "0")
        options.setCPUArenaAllocator(false)
        assets.open("field-range.onnx").use { environment.createSession(it.readBytes(), options) }
    }
    return session.use {
        val coordinates = floatArrayOf(point.latitude.toFloat(), point.longitude.toFloat(), week.toFloat())
        OnnxTensor.createTensor(environment, arrayOf(coordinates)).use { tensor ->
            session.run(mapOf("input" to tensor)).use { outputs ->
                val values = (outputs[0] as OnnxTensor).floatBuffer
                check(values.remaining() == labels.size)
                buildMap {
                    for (label in labels) {
                        val value = values.get()
                        if (value in 0f..1f && ' ' in label) put(label, value)
                    }
                }
            }
        }
    }
}
