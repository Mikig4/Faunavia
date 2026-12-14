package it.faunavia.app

import ai.onnxruntime.OnnxTensor
import ai.onnxruntime.OrtEnvironment
import ai.onnxruntime.OrtSession
import android.content.res.AssetManager
import it.faunavia.domain.GeoPoint
import it.faunavia.local.FieldRecord
import java.time.LocalDate
import kotlin.math.*

/** BirdNET uses four bins per month, not ISO calendar weeks. */
internal fun fieldWeek(date: LocalDate): Int = (date.monthValue - 1) * 4 + minOf(4, (date.dayOfMonth - 1) / 7 + 1)

internal fun localHistory(point: GeoPoint, records: List<FieldRecord>): Set<String> {
    val lat = Math.toRadians(point.latitude)
    val limit = sin(10.0 / (2 * 6371.0)).pow(2)
    return records.asSequence().filter {
        val other = Math.toRadians(it.latitude)
        val a = sin((lat - other) / 2).pow(2) + cos(lat) * cos(other) *
            sin(Math.toRadians(point.longitude - it.longitude) / 2).pow(2)
        a <= limit
    }.map { speciesKey(it.scientificName) }.toSet()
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
