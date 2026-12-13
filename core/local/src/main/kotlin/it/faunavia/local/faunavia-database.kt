package it.faunavia.local

import android.content.Context
import androidx.room.Database
import androidx.room.Room
import androidx.room.RoomDatabase
import androidx.room.migration.Migration
import androidx.sqlite.db.SupportSQLiteDatabase

@Database(
    entities = [TaxonRow::class, TaxonAliasRow::class, TaxonPreviewRow::class, SpeciesProfileRow::class,
        SuggestionProfileRow::class, ObservationRow::class, ObservationPhotoRow::class,
        RouteRow::class, SourceEvidenceRow::class, OccurrenceCacheRow::class, AppSettingsRow::class,
        TripRow::class, OutingRow::class, SavedTripPlaceRow::class, SavedTripResultRow::class, UnidentifiedRow::class, WishlistRow::class, DraftPhotoRow::class,
        DailySummaryDeliveryRow::class, PersonalModelRow::class, ObservationVideoRow::class, DraftVideoRow::class, FieldEncounter::class],
    version = 13,
    exportSchema = true,
)
abstract class FaunaviaDatabase : RoomDatabase() {
    abstract fun dao(): LocalDao

    companion object {
        // V1 is the initial F2 schema fixture; F1 shipped without a database.
        // Preserve existing settings and use a deterministic zone for legacy rows.
        val MIGRATION_1_2 = object : Migration(1, 2) {
            override fun migrate(db: SupportSQLiteDatabase) {
                db.execSQL("ALTER TABLE app_settings ADD COLUMN zoneId TEXT NOT NULL DEFAULT 'UTC'")
                installIntegrity(db)
            }
        }

        /** F3 indexes selected names locally without bundling a global taxonomy snapshot. */
        val MIGRATION_2_3 = object : Migration(2, 3) {
            override fun migrate(db: SupportSQLiteDatabase) {
                db.execSQL("""
                    CREATE TABLE IF NOT EXISTS `taxon_aliases` (
                        `taxonId` TEXT NOT NULL,
                        `name` TEXT NOT NULL,
                        `normalizedName` TEXT NOT NULL,
                        PRIMARY KEY(`taxonId`, `name`),
                        FOREIGN KEY(`taxonId`) REFERENCES `taxa`(`id`) ON UPDATE NO ACTION ON DELETE CASCADE
                    )
                """.trimIndent())
                db.execSQL("CREATE INDEX IF NOT EXISTS `index_taxon_aliases_taxonId` ON `taxon_aliases` (`taxonId`)")
                db.execSQL("CREATE INDEX IF NOT EXISTS `index_taxon_aliases_normalizedName` ON `taxon_aliases` (`normalizedName`)")
                installIntegrity(db)
            }
        }

        /** F4 persists the number of animals while preserving every legacy diary row as one observation. */
        val MIGRATION_3_4 = object : Migration(3, 4) {
            override fun migrate(db: SupportSQLiteDatabase) {
                db.execSQL("ALTER TABLE observations ADD COLUMN quantity INTEGER NOT NULL DEFAULT 1")
                installIntegrity(db)
            }
        }

        /** F6 persists normalized occurrence cache entries with their TTL and full provenance. */
        val MIGRATION_4_5 = object : Migration(4, 5) {
            override fun migrate(db: SupportSQLiteDatabase) {
                db.execSQL("""
                    CREATE TABLE IF NOT EXISTS `occurrence_cache` (
                        `key` TEXT NOT NULL,
                        `cachedAt` TEXT NOT NULL,
                        `expiresAt` TEXT NOT NULL,
                        `occurrences` TEXT NOT NULL,
                        PRIMARY KEY(`key`)
                    )
                """.trimIndent())
                installIntegrity(db)
            }
        }

        /** Add nullable links without rebuilding the diary table or cascading its existing photos. */
        val MIGRATION_5_6 = object : Migration(5, 6) {
            override fun migrate(db: SupportSQLiteDatabase) {
                db.execSQL("ALTER TABLE observations ADD COLUMN tripId TEXT")
                db.execSQL("ALTER TABLE observations ADD COLUMN outingId TEXT")
                db.execSQL("CREATE INDEX index_observations_tripId ON observations(tripId)")
                db.execSQL("CREATE INDEX index_observations_outingId ON observations(outingId)")
                db.execSQL("CREATE TABLE IF NOT EXISTS trips (id TEXT NOT NULL, payload TEXT NOT NULL, PRIMARY KEY(id))")
                for (table in listOf("outings", "saved_trip_places")) {
                    db.execSQL("CREATE TABLE IF NOT EXISTS $table (id TEXT NOT NULL, tripId TEXT NOT NULL, payload TEXT NOT NULL, PRIMARY KEY(id), FOREIGN KEY(tripId) REFERENCES trips(id) ON UPDATE NO ACTION ON DELETE CASCADE)")
                    db.execSQL("CREATE INDEX index_${table}_tripId ON $table(tripId)")
                }
                db.execSQL("CREATE TABLE IF NOT EXISTS saved_trip_results (id TEXT NOT NULL, tripId TEXT NOT NULL, outingId TEXT, payload TEXT NOT NULL, PRIMARY KEY(id), FOREIGN KEY(tripId) REFERENCES trips(id) ON UPDATE NO ACTION ON DELETE CASCADE, FOREIGN KEY(outingId) REFERENCES outings(id) ON UPDATE NO ACTION ON DELETE SET NULL)")
                db.execSQL("CREATE INDEX index_saved_trip_results_tripId ON saved_trip_results(tripId)")
                db.execSQL("CREATE INDEX index_saved_trip_results_outingId ON saved_trip_results(outingId)")
                db.execSQL("CREATE TABLE IF NOT EXISTS unidentified_drafts (id TEXT NOT NULL, observedAt TEXT NOT NULL, zoneId TEXT NOT NULL, latitude REAL, longitude REAL, notes TEXT NOT NULL, quantity INTEGER NOT NULL, tripId TEXT, outingId TEXT, createdAt TEXT NOT NULL, updatedAt TEXT NOT NULL, PRIMARY KEY(id))")
                db.execSQL("CREATE INDEX index_unidentified_drafts_tripId ON unidentified_drafts(tripId)")
                db.execSQL("CREATE INDEX index_unidentified_drafts_outingId ON unidentified_drafts(outingId)")
                installIntegrity(db)
            }
        }

        val MIGRATION_6_7 = object : Migration(6, 7) {
            override fun migrate(db: SupportSQLiteDatabase) {
                db.execSQL("ALTER TABLE suggestion_profiles ADD COLUMN schemaVersion INTEGER NOT NULL DEFAULT 1")
                db.execSQL("UPDATE suggestion_profiles SET schemaVersion = 0")
                db.execSQL("CREATE TABLE IF NOT EXISTS wishlist (taxonId TEXT NOT NULL, addedAt TEXT NOT NULL, PRIMARY KEY(taxonId), FOREIGN KEY(taxonId) REFERENCES taxa(id) ON UPDATE NO ACTION ON DELETE RESTRICT)")
                installIntegrity(db)
            }
        }

        val MIGRATION_7_8 = object : Migration(7, 8) {
            override fun migrate(db: SupportSQLiteDatabase) {
                db.execSQL("ALTER TABLE observation_photos ADD COLUMN width INTEGER NOT NULL DEFAULT 0")
                db.execSQL("ALTER TABLE observation_photos ADD COLUMN height INTEGER NOT NULL DEFAULT 0")
                db.execSQL("ALTER TABLE observation_photos ADD COLUMN orientation INTEGER NOT NULL DEFAULT 1")
                db.execSQL("ALTER TABLE observation_photos ADD COLUMN thumbnailPath TEXT")
                db.execSQL("CREATE TABLE IF NOT EXISTS draft_photos (id TEXT NOT NULL, observationId TEXT NOT NULL, relativePath TEXT NOT NULL, sha256 TEXT NOT NULL, byteSize INTEGER NOT NULL, mimeType TEXT NOT NULL, width INTEGER NOT NULL DEFAULT 0, height INTEGER NOT NULL DEFAULT 0, orientation INTEGER NOT NULL DEFAULT 1, thumbnailPath TEXT, PRIMARY KEY(id), FOREIGN KEY(observationId) REFERENCES unidentified_drafts(id) ON UPDATE NO ACTION ON DELETE CASCADE)")
                db.execSQL("CREATE INDEX index_draft_photos_observationId ON draft_photos(observationId)")
                installIntegrity(db)
            }
        }

        val MIGRATION_8_9 = object : Migration(8, 9) {
            override fun migrate(db: SupportSQLiteDatabase) {
                db.execSQL("CREATE TABLE IF NOT EXISTS daily_summary_deliveries (date TEXT NOT NULL, zoneId TEXT NOT NULL, notifiedAt TEXT NOT NULL, PRIMARY KEY(date))")
            }
        }

        val MIGRATION_9_10 = object : Migration(9, 10) {
            override fun migrate(db: SupportSQLiteDatabase) {
                db.execSQL("CREATE TABLE IF NOT EXISTS personal_models (taxonId TEXT NOT NULL, scientificName TEXT NOT NULL, relativePath TEXT NOT NULL, sha256 TEXT NOT NULL, byteSize INTEGER NOT NULL, author TEXT NOT NULL, source TEXT NOT NULL, license TEXT NOT NULL, modifications TEXT NOT NULL, importedAt TEXT NOT NULL, PRIMARY KEY(taxonId))")
            }
        }

        val MIGRATION_10_11 = object : Migration(10, 11) {
            override fun migrate(db: SupportSQLiteDatabase) {
                for ((table, owner) in listOf("observation_videos" to "observations", "draft_videos" to "unidentified_drafts")) {
                    db.execSQL("CREATE TABLE IF NOT EXISTS `$table` (memoryId TEXT NOT NULL, relativePath TEXT NOT NULL, sha256 TEXT NOT NULL, byteSize INTEGER NOT NULL, durationMs INTEGER NOT NULL, width INTEGER NOT NULL, height INTEGER NOT NULL, PRIMARY KEY(memoryId), FOREIGN KEY(memoryId) REFERENCES `$owner`(id) ON UPDATE NO ACTION ON DELETE CASCADE)")
                }
            }
        }

        /** Preserve existing memories and taxonomy; a personal name belongs only to its observation. */
        val MIGRATION_11_12 = object : Migration(11, 12) {
            override fun migrate(db: SupportSQLiteDatabase) {
                db.execSQL("ALTER TABLE observations ADD COLUMN personalCommonName TEXT DEFAULT NULL")
            }
        }

        val MIGRATION_12_13 = object : Migration(12, 13) {
            override fun migrate(db: SupportSQLiteDatabase) {
                db.execSQL("""CREATE TABLE field_encounters (id TEXT NOT NULL PRIMARY KEY, draftId TEXT, observationId TEXT,
                    kind TEXT NOT NULL, capturedAt TEXT NOT NULL, latitude REAL, longitude REAL, audioPath TEXT, audioSha256 TEXT,
                    FOREIGN KEY(draftId) REFERENCES unidentified_drafts(id) ON UPDATE NO ACTION ON DELETE CASCADE,
                    FOREIGN KEY(observationId) REFERENCES observations(id) ON UPDATE NO ACTION ON DELETE CASCADE)""")
                db.execSQL("CREATE INDEX index_field_encounters_draftId ON field_encounters(draftId)")
                db.execSQL("CREATE INDEX index_field_encounters_observationId ON field_encounters(observationId)")
            }
        }

        fun open(context: Context, name: String = "faunavia.db"): FaunaviaDatabase =
            Room.databaseBuilder(context.applicationContext, FaunaviaDatabase::class.java, name)
                .addMigrations(MIGRATION_1_2, MIGRATION_2_3, MIGRATION_3_4, MIGRATION_4_5, MIGRATION_5_6, MIGRATION_6_7, MIGRATION_7_8, MIGRATION_8_9, MIGRATION_9_10, MIGRATION_10_11, MIGRATION_11_12, MIGRATION_12_13)
                .addCallback(INTEGRITY_CALLBACK)
                .build()

        val INTEGRITY_CALLBACK = object : Callback() {
            override fun onCreate(db: SupportSQLiteDatabase) { installIntegrity(db) }
            override fun onOpen(db: SupportSQLiteDatabase) { installIntegrity(db) }
        }

        internal fun installIntegrity(db: SupportSQLiteDatabase) {
            val hasWishlist = db.query("SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'wishlist'").use { it.moveToFirst() }
            if (hasWishlist) {
                for (operation in listOf("INSERT", "UPDATE")) {
                    db.execSQL("""
                        CREATE TRIGGER IF NOT EXISTS wishlist_taxon_${operation.lowercase()}
                        BEFORE $operation ON wishlist
                        WHEN NOT EXISTS (SELECT 1 FROM taxa WHERE id = NEW.taxonId AND kingdom = 'Animalia' AND status = 'ACCEPTED')
                        BEGIN SELECT RAISE(ABORT, 'Wishlist requires accepted Animalia taxon'); END
                    """.trimIndent())
                }
                db.execSQL("""
                    CREATE TRIGGER IF NOT EXISTS protect_wished_taxon BEFORE UPDATE ON taxa
                    WHEN EXISTS (SELECT 1 FROM wishlist WHERE taxonId = OLD.id)
                        AND (NEW.kingdom != 'Animalia' OR NEW.status != 'ACCEPTED')
                    BEGIN SELECT RAISE(ABORT, 'Wishlist taxon must remain accepted Animalia'); END
                """.trimIndent())
            }
            for (operation in listOf("INSERT", "UPDATE")) {
                db.execSQL("""
                    CREATE TRIGGER IF NOT EXISTS observation_taxon_${operation.lowercase()}
                    BEFORE $operation ON observations
                    WHEN length(trim(NEW.taxonId)) = 0 OR NOT EXISTS (SELECT 1 FROM taxa WHERE id = NEW.taxonId
                        AND kingdom = 'Animalia' AND status = 'ACCEPTED')
                    BEGIN SELECT RAISE(ABORT, 'Observation requires accepted Animalia taxon'); END
                """.trimIndent())
            }
            db.execSQL("""
                CREATE TRIGGER IF NOT EXISTS protect_observed_taxon
                BEFORE UPDATE ON taxa
                WHEN (NEW.kingdom != 'Animalia' OR NEW.status != 'ACCEPTED')
                    AND EXISTS (SELECT 1 FROM observations WHERE taxonId = OLD.id)
                BEGIN SELECT RAISE(ABORT, 'Taxon is referenced by diary'); END
            """.trimIndent())
            db.query("SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'trips'").use {
                if (!it.moveToFirst()) return
            }
            for (table in listOf("observations", "unidentified_drafts", "saved_trip_results")) {
                for (operation in listOf("INSERT", "UPDATE")) {
                    db.execSQL("""
                        CREATE TRIGGER IF NOT EXISTS ${table}_link_${operation.lowercase()}
                        BEFORE $operation ON $table
                        WHEN (NEW.tripId IS NOT NULL AND NOT EXISTS (SELECT 1 FROM trips WHERE id = NEW.tripId))
                          OR (NEW.outingId IS NOT NULL AND (NEW.tripId IS NULL OR NOT EXISTS
                            (SELECT 1 FROM outings WHERE id = NEW.outingId AND tripId = NEW.tripId)))
                        BEGIN SELECT RAISE(ABORT, 'Memory requires a matching trip and outing'); END
                    """.trimIndent())
                }
            }
            db.execSQL("""
                CREATE TRIGGER IF NOT EXISTS unlink_trip_memories BEFORE DELETE ON trips
                BEGIN
                  UPDATE observations SET tripId = NULL, outingId = NULL WHERE tripId = OLD.id;
                  UPDATE unidentified_drafts SET tripId = NULL, outingId = NULL WHERE tripId = OLD.id;
                END
            """.trimIndent())
            db.execSQL("""
                CREATE TRIGGER IF NOT EXISTS unlink_outing_memories BEFORE DELETE ON outings
                BEGIN
                  UPDATE observations SET outingId = NULL WHERE outingId = OLD.id;
                  UPDATE unidentified_drafts SET outingId = NULL WHERE outingId = OLD.id;
                END
            """.trimIndent())
            db.execSQL("""
                CREATE TRIGGER IF NOT EXISTS protect_outing_trip BEFORE UPDATE OF tripId ON outings
                WHEN NEW.tripId != OLD.tripId
                BEGIN SELECT RAISE(ABORT, 'An outing cannot move between trips'); END
            """.trimIndent())
            for ((table, other) in listOf("observations" to "unidentified_drafts", "unidentified_drafts" to "observations")) {
                for (operation in listOf("INSERT", "UPDATE")) db.execSQL("""
                    CREATE TRIGGER IF NOT EXISTS ${table}_identity_${operation.lowercase()}
                    BEFORE $operation ON $table
                    WHEN EXISTS (SELECT 1 FROM $other WHERE id = NEW.id)
                    BEGIN SELECT RAISE(ABORT, 'Memory identity already exists'); END
                """.trimIndent())
            }
        }
    }
}
