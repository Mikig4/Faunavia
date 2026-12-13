package it.faunavia.app

import android.graphics.Bitmap
import android.graphics.Color
import android.net.Uri
import androidx.core.graphics.createBitmap
import androidx.room.testing.MigrationTestHelper
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import it.faunavia.domain.GeoPoint
import it.faunavia.domain.ObservationDraft
import it.faunavia.local.EncounterKind
import it.faunavia.local.FaunaviaDatabase
import java.io.ByteArrayOutputStream
import java.io.File
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.time.ZoneId
import java.util.UUID
import kotlinx.coroutines.runBlocking
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class FieldEncounterTest {
    private val instrumentation = InstrumentationRegistry.getInstrumentation()
    private val app = instrumentation.targetContext.applicationContext as FaunaviaApplication
    @get:Rule val migration = MigrationTestHelper(instrumentation, FaunaviaDatabase::class.java)

    @Test fun previousDiaryMigratesWithoutInventingEncounters() {
        val name = "field-migration.db"
        migration.createDatabase(name, 12).use {
            it.execSQL("INSERT INTO app_settings VALUES (1, 0, 1200, 'Europe/Rome')")
        }
        migration.runMigrationsAndValidate(name, 13, true, FaunaviaDatabase.MIGRATION_12_13).use {
            it.query("SELECT COUNT(*) FROM field_encounters").use { c -> assertTrue(c.moveToFirst()); assertEquals(0, c.getInt(0)) }
            it.query("SELECT zoneId FROM app_settings").use { c -> assertTrue(c.moveToFirst()); assertEquals("Europe/Rome", c.getString(0)) }
        }
        app.deleteDatabase(name)
    }

    @Test fun lastEightSecondsSurviveTripSaveIdentificationAndBackup() = runBlocking<Unit> {
        val ring = CallBuffer()
        assertNull(ring.wav())
        val n = CallBuffer.CAPACITY
        ring.append(ShortArray(n) { 17 }, n)
        val tail = ShortArray(1024) { 92 }
        ring.append(tail, tail.size)
        val wav = requireNotNull(ring.wav())
        val pcm = ByteBuffer.wrap(wav).order(ByteOrder.LITTLE_ENDIAN)
        assertEquals(17, pcm.getShort(44).toInt())
        assertEquals(17, pcm.getShort(44 + 2 * (n - tail.size - 1)).toInt())
        assertEquals(92, pcm.getShort(44 + 2 * (n - tail.size)).toInt())
        val trip = f8bTrip()
        val local = app.repositories
        local.trips.save(trip)
        val id = UUID.randomUUID().toString()
        val destination = FieldDestination(trip.id, null, null)
        val position = GeoPoint(45.13, 9.18)
        app.fieldEncounters.save(id, destination, f8bNow, position, EncounterKind.HEARD, wav = wav)
        app.fieldEncounters.save(id, destination, f8bNow, position, EncounterKind.HEARD, wav = wav)
        assertEquals(trip.id, local.unidentified.get(id)!!.input.tripId)
        assertEquals(position, local.unidentified.get(id)!!.input.location)
        assertEquals(f8bNow, local.unidentified.get(id)!!.input.observedAt)
        val first = local.encounters(id).single()
        assertEquals(EncounterKind.HEARD.name, first.kind)
        local.catalogue.saveTaxon(f8bTaxon)
        local.unidentified.convert(ObservationDraft(id, f8bTaxon.id, f8bNow, ZoneId.systemDefault(), tripId = trip.id))
        assertEquals(id, local.encounters(id).single().observationId)
        local.labelEncounter(id, EncounterKind.UNKNOWN)
        val bytes = ByteArrayOutputStream()
        val archive = app.localBackup
        archive.export(bytes)
        archive.restore(archive.prepare(bytes.toByteArray().inputStream()))
        val restored = local.encounters(id).single()
        assertEquals(EncounterKind.UNKNOWN.name, restored.kind)
        assertNotEquals(first.audioPath, restored.audioPath)
        val file = audioFile(app.noBackupFilesDir, requireNotNull(restored.audioPath))
        assertArrayEquals(wav, file.readBytes())
        val manager = MemoryPhotos(app.privatePhotos, local.diary, local.unidentified, app.memoryVideos, app.fieldEncounters)
        assertTrue(manager.deleteMemory(id, true))
        assertFalse(file.exists())
        assertTrue(local.encounters(id).isEmpty())
    }

    @Test fun subjectScoreIgnoresStrongerEdgesOnTheOtherSideOfThePhoto() {
        val file = File(app.cacheDir, "local-detail.jpg")
        fun score(sharpLeft: Boolean): Pair<Double, Double> {
            val bitmap = createBitmap(400, 200)
            for (y in 0 until 200) for (x in 0 until 400) {
                val pattern = (x < 200) == sharpLeft
                bitmap.setPixel(x, y, if (pattern && (x / 2 + y / 2) % 2 == 0) Color.BLACK else Color.WHITE)
            }
            file.outputStream().use { bitmap.compress(Bitmap.CompressFormat.JPEG, 98, it) }
            bitmap.recycle()
            val uri = Uri.fromFile(file)
            return requireNotNull(localSharpness(app.contentResolver, uri, FramePoint(.25f, .5f), 0)) to
                requireNotNull(localSharpness(app.contentResolver, uri, FramePoint(.75f, .5f), 0))
        }
        try {
            val left = score(true)
            val right = score(false)
            assertTrue(left.first > right.first)
            assertTrue(right.second > left.second)
            assertEquals(FramePoint(.5f, .75f), FramePoint(.25f, .5f).rotated(-90))
        } finally { file.delete() }
    }
}
