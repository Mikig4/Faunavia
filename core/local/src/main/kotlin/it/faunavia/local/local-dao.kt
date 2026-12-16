package it.faunavia.local

import androidx.room.Dao
import androidx.room.Insert
import androidx.room.Query
import androidx.room.Update
import androidx.room.Upsert

/** Blocking DAO is confined to the repository IO dispatcher; Room still rejects main-thread access. */
@Dao
interface LocalDao {
    @Query("SELECT * FROM field_encounters WHERE draftId = :id OR observationId = :id ORDER BY capturedAt DESC")
    fun encounters(id: String): List<FieldEncounter>
    @Query("SELECT * FROM field_encounters") fun allEncounters(): List<FieldEncounter>
    @Query("SELECT * FROM field_encounters WHERE id = :id") fun encounter(id: String): FieldEncounter?
    @Insert fun insertEncounter(value: FieldEncounter)
    @Query("UPDATE field_encounters SET kind = :kind WHERE id = :id") fun labelEncounter(id: String, kind: String): Int
    @Query("SELECT * FROM observation_videos WHERE memoryId = :id") fun observationVideo(id: String): ObservationVideoRow?
    @Query("SELECT * FROM draft_videos WHERE memoryId = :id") fun draftVideo(id: String): DraftVideoRow?
    @Query("SELECT * FROM observation_videos") fun observationVideos(): List<ObservationVideoRow>
    @Query("SELECT * FROM draft_videos") fun draftVideos(): List<DraftVideoRow>
    @Upsert fun saveVideo(video: ObservationVideoRow)
    @Upsert fun saveDraftVideo(video: DraftVideoRow)
    @Query("DELETE FROM observation_videos WHERE memoryId = :id") fun deleteVideo(id: String)
    @Query("DELETE FROM draft_videos WHERE memoryId = :id") fun deleteDraftVideo(id: String)

    // Read-only archive compatibility for the retired feature; no application CRUD API.
    @Query("SELECT * FROM personal_models ORDER BY taxonId")
    fun legacyAttachments(): List<PersonalModelRow>

    @Query("SELECT * FROM taxa") fun allTaxa(): List<TaxonRow>
    @Query("SELECT * FROM taxon_aliases") fun allAliases(): List<TaxonAliasRow>
    @Query("SELECT * FROM taxon_previews") fun allPreviews(): List<TaxonPreviewRow>
    @Query("SELECT * FROM species_profiles") fun allProfiles(): List<SpeciesProfileRow>
    @Query("SELECT * FROM suggestion_profiles") fun allSuggestions(): List<SuggestionProfileRow>
    @Query("SELECT * FROM source_evidence") fun allEvidence(): List<SourceEvidenceRow>
    @Query("SELECT * FROM occurrence_cache") fun allOccurrenceCache(): List<OccurrenceCacheRow>
    @Query("SELECT * FROM observation_photos") fun allPhotos(): List<ObservationPhotoRow>
    @Query("SELECT * FROM draft_photos") fun allDraftPhotos(): List<DraftPhotoRow>
    @Query("SELECT * FROM outings") fun allOutings(): List<OutingRow>
    @Query("SELECT * FROM saved_trip_places") fun allTripPlaces(): List<SavedTripPlaceRow>
    @Query("SELECT * FROM saved_trip_results") fun allTripResults(): List<SavedTripResultRow>
    @Query("SELECT * FROM daily_summary_deliveries") fun allDeliveries(): List<DailySummaryDeliveryRow>
    @Query("INSERT OR IGNORE INTO wishlist(taxonId, addedAt) VALUES (:taxonId, :addedAt)") fun addWish(taxonId: String, addedAt: String)
    @Query("DELETE FROM wishlist WHERE taxonId = :taxonId") fun removeWish(taxonId: String)
    @Query("SELECT * FROM wishlist ORDER BY taxonId") fun wishes(): List<WishlistRow>
    @Upsert fun saveTrip(row: TripRow)
    @Query("SELECT * FROM trips WHERE id = :id") fun trip(id: String): TripRow?
    @Query("SELECT * FROM trips ORDER BY id") fun trips(): List<TripRow>
    @Query("DELETE FROM trips WHERE id = :id") fun deleteTrip(id: String)
    @Upsert fun saveOuting(row: OutingRow)
    @Query("SELECT * FROM outings WHERE id = :id") fun outing(id: String): OutingRow?
    @Query("SELECT * FROM outings WHERE tripId = :tripId ORDER BY id") fun outings(tripId: String): List<OutingRow>
    @Query("DELETE FROM outings WHERE id = :id") fun deleteOuting(id: String)
    @Upsert fun saveTripPlace(row: SavedTripPlaceRow)
    @Query("SELECT * FROM saved_trip_places WHERE tripId = :tripId ORDER BY id") fun tripPlaces(tripId: String): List<SavedTripPlaceRow>
    @Query("DELETE FROM saved_trip_places WHERE id = :id") fun deleteTripPlace(id: String)
    @Upsert fun saveTripResult(row: SavedTripResultRow)
    @Query("SELECT * FROM saved_trip_results WHERE tripId = :tripId ORDER BY id") fun tripResults(tripId: String): List<SavedTripResultRow>
    @Query("DELETE FROM saved_trip_results WHERE id = :id") fun deleteTripResult(id: String)
    @Upsert fun saveUnidentified(row: UnidentifiedRow)
    @Query("SELECT * FROM unidentified_drafts WHERE id = :id") fun unidentified(id: String): UnidentifiedRow?
    @Query("SELECT * FROM unidentified_drafts ORDER BY observedAt, id") fun unidentifiedDrafts(): List<UnidentifiedRow>
    @Query("DELETE FROM unidentified_drafts WHERE id = :id") fun deleteUnidentified(id: String)
    @Upsert fun saveTaxon(row: TaxonRow)
    @Query("SELECT * FROM taxa WHERE id = :id") fun taxon(id: String): TaxonRow?
    @Upsert fun saveAliases(rows: List<TaxonAliasRow>)
    @Query("DELETE FROM taxon_aliases WHERE taxonId = :taxonId") fun deleteAliases(taxonId: String)
    @Query("SELECT * FROM taxon_aliases WHERE taxonId = :taxonId ORDER BY normalizedName, name") fun aliases(taxonId: String): List<TaxonAliasRow>
    @Query("""
        SELECT taxa.* FROM taxa
        LEFT JOIN taxon_aliases aliases ON aliases.taxonId = taxa.id
        WHERE taxa.kingdom = 'Animalia' AND taxa.status = 'ACCEPTED' AND (
            lower(taxa.scientificName) LIKE :pattern OR
            lower(COALESCE(taxa.commonName, '')) LIKE :pattern OR
            aliases.normalizedName LIKE :pattern
        )
        GROUP BY taxa.id
        ORDER BY CASE upper(taxa.rank) WHEN 'SPECIES' THEN 0 WHEN 'SUBSPECIES' THEN 1 ELSE 2 END,
            taxa.scientificName COLLATE NOCASE, taxa.id
        LIMIT :limit
    """)
    fun searchTaxa(pattern: String, limit: Int): List<TaxonRow>
    @Query("DELETE FROM taxa WHERE id = :id") fun deleteTaxon(id: String)
    @Upsert fun savePreview(row: TaxonPreviewRow)
    @Query("SELECT * FROM taxon_previews WHERE taxonId = :id") fun preview(id: String): TaxonPreviewRow?
    @Upsert fun saveProfile(row: SpeciesProfileRow)
    @Query("SELECT * FROM species_profiles WHERE taxonId = :id") fun profile(id: String): SpeciesProfileRow?
    @Upsert fun saveSuggestion(row: SuggestionProfileRow)
    @Query("SELECT * FROM suggestion_profiles WHERE taxonId = :id AND area = :area") fun suggestion(id: String, area: String): SuggestionProfileRow?
    @Upsert fun saveEvidence(row: SourceEvidenceRow)
    @Query("SELECT * FROM source_evidence WHERE taxonId = :id ORDER BY id") fun evidence(id: String): List<SourceEvidenceRow>
    @Upsert fun saveOccurrenceCache(row: OccurrenceCacheRow)
    @Query("SELECT * FROM occurrence_cache WHERE `key` = :key") fun occurrenceCache(key: String): OccurrenceCacheRow?
    @Query("DELETE FROM occurrence_cache WHERE `key` = :key") fun deleteOccurrenceCache(key: String)
    @Query("DELETE FROM occurrence_cache") fun clearOccurrenceCache()

    @Insert fun insertObservation(row: ObservationRow)
    @Update fun updateObservation(row: ObservationRow): Int
    @Query("SELECT * FROM observations WHERE id = :id") fun observation(id: String): ObservationRow?
    @Query("SELECT * FROM observations ORDER BY observedEpochSecond, id") fun observations(): List<ObservationRow>

    // A small projection keeps notes, photos and other private fields off the recognition path.
    @Query("""
        SELECT t.scientificName, o.latitude, o.longitude, o.observedEpochSecond, o.zoneId
        FROM observations o JOIN taxa t ON t.id = o.taxonId
        WHERE o.observedEpochSecond BETWEEN :since AND :now
        AND t.kingdom = 'Animalia' AND t.status = 'ACCEPTED'
        AND o.latitude BETWEEN :south AND :north AND o.longitude IS NOT NULL
        ORDER BY o.observedEpochSecond DESC, o.id LIMIT 2000
    """)
    fun fieldHistory(since: Long, now: Long, south: Double, north: Double): List<FieldRecord>
    @Query("SELECT * FROM observations WHERE observedEpochSecond >= :start AND observedEpochSecond < :end ORDER BY observedEpochSecond, id")
    fun observationsBetween(start: Long, end: Long): List<ObservationRow>
    @Query("DELETE FROM observations WHERE id = :id") fun deleteObservation(id: String)
    @Insert fun insertPhoto(row: ObservationPhotoRow)
    @Query("SELECT * FROM observation_photos WHERE observationId = :id ORDER BY id") fun photos(id: String): List<ObservationPhotoRow>
    @Query("SELECT * FROM observation_photos WHERE id = :id") fun photo(id: String): ObservationPhotoRow?
    @Query("DELETE FROM observation_photos WHERE id = :id") fun deletePhoto(id: String)
    @Insert fun insertDraftPhoto(row: DraftPhotoRow)
    @Query("SELECT * FROM draft_photos WHERE observationId = :id ORDER BY id") fun draftPhotos(id: String): List<DraftPhotoRow>
    @Query("SELECT * FROM draft_photos WHERE id = :id") fun draftPhoto(id: String): DraftPhotoRow?
    @Query("DELETE FROM draft_photos WHERE id = :id") fun deleteDraftPhoto(id: String)

    @Upsert fun saveRoute(row: RouteRow)
    @Query("SELECT * FROM routes WHERE id = :id") fun route(id: String): RouteRow?
    @Query("SELECT * FROM routes ORDER BY id") fun routes(): List<RouteRow>
    @Query("DELETE FROM routes WHERE id = :id") fun deleteRoute(id: String)
    @Upsert fun saveSettings(row: AppSettingsRow)
    @Query("SELECT * FROM app_settings WHERE id = 1") fun settings(): AppSettingsRow?
    @Query("SELECT * FROM daily_summary_deliveries WHERE date = :date") fun summaryDelivery(date: String): DailySummaryDeliveryRow?
    @Insert fun insertSummaryDelivery(row: DailySummaryDeliveryRow)
}
